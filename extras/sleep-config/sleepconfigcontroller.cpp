#include "sleepconfigcontroller.hpp"

#include <qbytearray.h>
#include <qdir.h>
#include <qstringlist.h>

#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

namespace helysium::sleepconfig {

using Qt::StringLiterals::operator""_s;

namespace {

constexpr const char* kActionCustom = "org.helysium.shell.suspend-with-delay";
constexpr const char* kActionHibernate = "org.freedesktop.login1.hibernate";
constexpr const char* kActionSuspend = "org.freedesktop.login1.suspend";
constexpr const char* kActionHibernateMulti = "org.freedesktop.login1.hibernate-multiple-sessions";
constexpr const char* kActionSuspendMulti = "org.freedesktop.login1.suspend-multiple-sessions";

int openDirectoryNoFollow(const QString& dirPath, bool createIfMissing, QString& errOut) {
    const QByteArray raw = QDir::cleanPath(dirPath).toUtf8();
    if (raw.isEmpty() || raw.at(0) != '/') {
        errOut = u"Drop-in directory path must be absolute"_s;
        return -1;
    }

    const QList<QByteArray> parts = raw.split('/');
    int dirFd = ::open("/", O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (dirFd < 0) {
        errOut = QString::fromLocal8Bit(std::strerror(errno));
        return -1;
    }

    for (const QByteArray& seg : parts) {
        if (seg.isEmpty() || seg == ".")
            continue;
        if (seg == "..") {
            ::close(dirFd);
            errOut = u"Path traversal not allowed in drop-in directory"_s;
            return -1;
        }

        struct stat st {};
        if (::fstatat(dirFd, seg.constData(), &st, AT_SYMLINK_NOFOLLOW) == 0) {
            if (S_ISLNK(st.st_mode)) {
                ::close(dirFd);
                errOut = u"Refusing symlink in drop-in directory path"_s;
                return -1;
            }
            if (!S_ISDIR(st.st_mode)) {
                ::close(dirFd);
                errOut = u"Non-directory component in drop-in directory path"_s;
                return -1;
            }
        } else if (errno == ENOENT && createIfMissing) {
            if (::mkdirat(dirFd, seg.constData(), 0755) != 0 && errno != EEXIST) {
                errOut = QString::fromLocal8Bit(std::strerror(errno));
                ::close(dirFd);
                return -1;
            }
        } else {
            errOut = QString::fromLocal8Bit(std::strerror(errno));
            ::close(dirFd);
            return -1;
        }

        const int nextFd = ::openat(dirFd, seg.constData(), O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        ::close(dirFd);
        if (nextFd < 0) {
            errOut = QString::fromLocal8Bit(std::strerror(errno));
            return -1;
        }
        dirFd = nextFd;
    }

    return dirFd;
}

bool readFileStartsWithHeader(int dirFd, const char* fileName, const char* header) {
    struct stat st {};
    if (::fstatat(dirFd, fileName, &st, AT_SYMLINK_NOFOLLOW) != 0)
        return false;
    if (!S_ISREG(st.st_mode))
        return false;

    const int fd = ::openat(dirFd, fileName, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0)
        return false;

    const size_t headerLen = std::strlen(header);
    std::string buf(headerLen, '\0');
    const ssize_t n = ::read(fd, buf.data(), headerLen);
    ::close(fd);
    return n == static_cast<ssize_t>(headerLen) && buf == header;
}

} // namespace

SleepConfigController::SleepConfigController(
    SystemBackend& backend, QString dropInDir, GuardTimerStarter startGuard, GuardTimerStopper stopGuard)
    : m_backend(backend)
    , m_dropInDir(std::move(dropInDir))
    , m_startGuard(std::move(startGuard))
    , m_stopGuard(std::move(stopGuard)) {}

bool SleepConfigController::blockInhibitedContainsSleep(const QString& blockInhibited) {
    const QStringList tokens = blockInhibited.split(u':', Qt::SkipEmptyParts);
    for (const QString& tok : tokens) {
        if (tok.trimmed() == u"sleep"_s)
            return true;
    }
    return false;
}

quint64 SleepConfigController::computeGuardTimeoutMs(quint64 inhibitDelayMaxUSec) {
    const quint64 inhibitDelayMs = inhibitDelayMaxUSec / 1000ULL;
    if (inhibitDelayMs >= kMaxGuardTimeoutMs - kGuardMarginMs)
        return kMaxGuardTimeoutMs;
    return inhibitDelayMs + kGuardMarginMs;
}

bool SleepConfigController::hasManagedDropIn() const {
    QString err;
    const int dirFd = openDirectoryNoFollow(m_dropInDir, false, err);
    if (dirFd < 0)
        return false;
    const bool managed = readFileStartsWithHeader(dirFd, kDropInFileName, kManagedHeader);
    ::close(dirFd);
    return managed;
}

bool SleepConfigController::writeDropInAtomic(quint32 delayMinutes, QString& errOut) const {
    const int dirFd = openDirectoryNoFollow(m_dropInDir, true, errOut);
    if (dirFd < 0)
        return false;

    struct stat existingSt {};
    if (::fstatat(dirFd, kDropInFileName, &existingSt, AT_SYMLINK_NOFOLLOW) == 0) {
        if (S_ISLNK(existingSt.st_mode) || !S_ISREG(existingSt.st_mode)) {
            ::close(dirFd);
            errOut = u"Refusing to overwrite symlink or non-regular target drop-in"_s;
            return false;
        }
    }

    std::string tmpName;
    int tmpFd = -1;
    const pid_t pid = ::getpid();
    for (int attempt = 0; attempt < 32; ++attempt) {
        tmpName = ".50-helysium.conf.tmp." + std::to_string(pid) + "." + std::to_string(attempt);
        tmpFd = ::openat(dirFd, tmpName.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0644);
        if (tmpFd >= 0)
            break;
        if (errno != EEXIST) {
            errOut = QString::fromLocal8Bit(std::strerror(errno));
            ::close(dirFd);
            return false;
        }
    }

    if (tmpFd < 0) {
        errOut = u"Failed to create temporary drop-in file"_s;
        ::close(dirFd);
        return false;
    }

    const quint64 delaySeconds = static_cast<quint64>(delayMinutes) * 60ULL;
    const std::string content =
        std::string(kManagedHeader) + "\n[Sleep]\nHibernateDelaySec=" + std::to_string(delaySeconds) + "s\n";

    size_t written = 0;
    while (written < content.size()) {
        const ssize_t n = ::write(tmpFd, content.data() + written, content.size() - written);
        if (n < 0) {
            if (errno == EINTR)
                continue;
            errOut = QString::fromLocal8Bit(std::strerror(errno));
            ::close(tmpFd);
            ::unlinkat(dirFd, tmpName.c_str(), 0);
            ::close(dirFd);
            return false;
        }
        written += static_cast<size_t>(n);
    }

    if (::fchmod(tmpFd, 0644) != 0 || ::fsync(tmpFd) != 0) {
        errOut = QString::fromLocal8Bit(std::strerror(errno));
        ::close(tmpFd);
        ::unlinkat(dirFd, tmpName.c_str(), 0);
        ::close(dirFd);
        return false;
    }
    ::close(tmpFd);

    // Re-check target right before atomic rename to prevent symlink swaps.
    if (::fstatat(dirFd, kDropInFileName, &existingSt, AT_SYMLINK_NOFOLLOW) == 0 && S_ISLNK(existingSt.st_mode)) {
        ::unlinkat(dirFd, tmpName.c_str(), 0);
        ::close(dirFd);
        errOut = u"Refusing symlink target before atomic rename"_s;
        return false;
    }

    if (::renameat(dirFd, tmpName.c_str(), dirFd, kDropInFileName) != 0) {
        errOut = QString::fromLocal8Bit(std::strerror(errno));
        ::unlinkat(dirFd, tmpName.c_str(), 0);
        ::close(dirFd);
        return false;
    }

    ::close(dirFd);
    return true;
}

bool SleepConfigController::removeManagedDropIn() const {
    QString err;
    const int dirFd = openDirectoryNoFollow(m_dropInDir, false, err);
    if (dirFd < 0)
        return false;

    if (!readFileStartsWithHeader(dirFd, kDropInFileName, kManagedHeader)) {
        ::close(dirFd);
        return false;
    }

    const bool removed = ::unlinkat(dirFd, kDropInFileName, 0) == 0;
    ::close(dirFd);
    return removed;
}

void SleepConfigController::recoverOnStartup() {
    const SleepTargetState targetState = m_backend.querySleepTargetState();
    if (targetState == SleepTargetState::Inactive) {
        removeManagedDropIn();
        m_state = State::Idle;
    } else if (hasManagedDropIn()) {
        // Sleep target is active or undetermined: fail-safe by keeping drop-in until PrepareForSleep(false).
        m_state = State::Sleeping;
    } else {
        m_state = State::Idle;
    }
}

QString SleepConfigController::canSuspendThenHibernate(const QString& sender) {
    // Strictly read-only availability check: never writes any drop-in, never changes state,
    // never triggers sleep, and enforces the same Polkit checks on the original D-Bus sender.
    if (sender.trimmed().isEmpty())
        return u"no"_s;

    if (!m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionCustom))
        || !m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionHibernate))
        || !m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionSuspend))) {
        return u"no"_s;
    }

    const std::optional<int> activeUids = m_backend.countDistinctActiveSessionUids();
    if (!activeUids.has_value() || *activeUids > 1) {
        if (!m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionHibernateMulti))
            || !m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionSuspendMulti))) {
            return u"no"_s;
        }
    }

    if (m_state != State::Idle || m_backend.querySleepTargetState() != SleepTargetState::Inactive)
        return u"busy"_s;

    const QString canStatus = m_backend.queryCanSuspendThenHibernate().trimmed();
    if (canStatus != u"yes"_s) {
        if (canStatus == u"na"_s)
            return u"na"_s;
        if (canStatus == u"inhibited"_s || canStatus == u"inhibitor-blocked"_s
            || canStatus == u"challenge-inhibitor-blocked"_s) {
            return u"inhibited"_s;
        }
        return u"no"_s;
    }

    if (blockInhibitedContainsSleep(m_backend.queryBlockInhibited()))
        return u"inhibited"_s;

    return u"yes"_s;
}

CallResult SleepConfigController::suspendWithHibernateDelay(const QString& sender, quint32 delayMinutes) {
    if (sender.trimmed().isEmpty()) {
        return CallResult::failure(QString::fromLatin1(kErrUnauthorized), u"Missing D-Bus sender identity"_s);
    }

    if (delayMinutes < kMinDelayMinutes || delayMinutes > kMaxDelayMinutes) {
        return CallResult::failure(QString::fromLatin1(kErrInvalidArgs),
            u"Delay must be between 5 and 240 minutes"_s);
    }

    if (m_state != State::Idle || m_backend.querySleepTargetState() != SleepTargetState::Inactive) {
        return CallResult::failure(
            QString::fromLatin1(kErrBusy), u"A sleep transition is already in progress"_s);
    }

    // Polkit checks against the original D-Bus sender (flags=0, no interactive admin prompt).
    // Never checks or grants *-ignore-inhibit actions.
    if (!m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionCustom))) {
        return CallResult::failure(QString::fromLatin1(kErrUnauthorized),
            u"Not authorized to configure delayed hibernation from this session"_s);
    }
    if (!m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionHibernate))
        || !m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionSuspend))) {
        return CallResult::failure(QString::fromLatin1(kErrUnauthorized),
            u"Not authorized by Polkit/logind to suspend or hibernate this system"_s);
    }

    // Fail-closed: if ListSessions() fails (nullopt) or reports >1 distinct active UID,
    // enforce the multi-session Polkit actions so they are never bypassed.
    const std::optional<int> activeUids = m_backend.countDistinctActiveSessionUids();
    if (!activeUids.has_value() || *activeUids > 1) {
        if (!m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionHibernateMulti))
            || !m_backend.checkPolkitAuthorization(sender, QString::fromLatin1(kActionSuspendMulti))) {
            return CallResult::failure(QString::fromLatin1(kErrUnauthorized),
                u"Not authorized to suspend/hibernate while other users are logged in"_s);
        }
    }

    // Strict availability check: ONLY "yes" is accepted.
    const QString canStatus = m_backend.queryCanSuspendThenHibernate().trimmed();
    if (canStatus != u"yes"_s) {
        if (canStatus == u"na"_s) {
            return CallResult::failure(QString::fromLatin1(kErrHibernateUnavailable),
                u"Suspend-then-hibernate is not available on this system (check swap/resume configuration)"_s);
        }
        if (canStatus == u"inhibited"_s || canStatus == u"inhibitor-blocked"_s
            || canStatus == u"challenge-inhibitor-blocked"_s) {
            return CallResult::failure(
                QString::fromLatin1(kErrInhibited), u"Sleep is currently inhibited by another application"_s);
        }
        return CallResult::failure(QString::fromLatin1(kErrUnauthorized),
            u"Suspend-then-hibernate is not permitted on this system"_s);
    }

    if (blockInhibitedContainsSleep(m_backend.queryBlockInhibited())) {
        return CallResult::failure(
            QString::fromLatin1(kErrInhibited), u"Sleep is currently blocked by an active inhibitor"_s);
    }

    // Minimal window between drop-in creation and logind call.
    // Residual risk (SHELL-35.4): an external suspend-then-hibernate triggered in these
    // few milliseconds could read 50-helysium.conf for that single cycle before cleanup on resume.
    QString ioErr;
    if (!writeDropInAtomic(delayMinutes, ioErr)) {
        return CallResult::failure(
            QString::fromLatin1(kErrIoError), u"Failed to write runtime sleep drop-in: "_s + ioErr);
    }

    m_state = State::Armed;
    m_unknownGuardRetries = 0;
    const quint64 guardTimeoutMs = computeGuardTimeoutMs(m_backend.queryInhibitDelayMaxUSec());
    if (m_startGuard)
        m_startGuard(guardTimeoutMs);

    // flags = 0: strictly respects sleep inhibitors (never passes SD_LOGIND_IGNORE_INHIBITORS).
    const CallResult sleepRes = m_backend.callSuspendThenHibernateWithFlags(0);
    if (!sleepRes.ok) {
        // Check actual sleep.target state before removing the drop-in (e.g. D-Bus NoReply while sleep started).
        const SleepTargetState postState = m_backend.querySleepTargetState();
        if (postState == SleepTargetState::Inactive) {
            if (m_stopGuard)
                m_stopGuard();
            removeManagedDropIn();
            m_state = State::Idle;
        } else if (postState == SleepTargetState::Active) {
            if (m_stopGuard)
                m_stopGuard();
            m_state = State::Sleeping;
        }
        // If postState == Unknown: fail-safe — keep drop-in and remain Armed until PrepareForSleep or guard timeout.

        return CallResult::failure(
            sleepRes.errorName.isEmpty() ? QString::fromLatin1(kErrSleepFailed) : sleepRes.errorName,
            sleepRes.errorMessage.isEmpty() ? u"Failed to start suspend-then-hibernate"_s : sleepRes.errorMessage);
    }

    return CallResult::success();
}

void SleepConfigController::onPrepareForSleep(bool start) {
    if (m_state == State::Idle)
        return;

    if (m_state == State::Armed) {
        if (start) {
            if (m_stopGuard)
                m_stopGuard();
            m_unknownGuardRetries = 0;
            m_state = State::Sleeping;
        }
        // PrepareForSleep(false) while Armed belongs to a prior external cycle: ignore.
        return;
    }

    if (m_state == State::Sleeping && !start) {
        removeManagedDropIn();
        m_unknownGuardRetries = 0;
        m_state = State::Idle;
    }
}

void SleepConfigController::onGuardTimeout() {
    if (m_state != State::Armed)
        return;

    const SleepTargetState targetState = m_backend.querySleepTargetState();
    if (targetState == SleepTargetState::Active) {
        // Sleep actually started: preserve drop-in until PrepareForSleep(false).
        m_unknownGuardRetries = 0;
        m_state = State::Sleeping;
        return;
    }

    if (targetState == SleepTargetState::Inactive) {
        m_unknownGuardRetries = 0;
        removeManagedDropIn();
        m_state = State::Idle;
        return;
    }

    // SleepTargetState::Unknown: do not treat Unknown as proof that sleep did not start.
    // Re-check a bounded number of times before final cleanup so the controller never stays
    // stuck in Armed indefinitely and no stale drop-in persists after a failure.
    if (m_unknownGuardRetries < kMaxUnknownGuardRetries) {
        ++m_unknownGuardRetries;
        if (m_startGuard)
            m_startGuard(kUnknownRetryIntervalMs);
        return;
    }

    m_unknownGuardRetries = 0;
    removeManagedDropIn();
    m_state = State::Idle;
}

} // namespace helysium::sleepconfig
