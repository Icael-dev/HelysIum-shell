#include "sessionmanager.hpp"

#include <qdbusconnection.h>
#include <qdbuserror.h>
#include <qdbusmessage.h>
#include <qdbuspendingcall.h>
#include <qdbuspendingreply.h>
#include <qdbusreply.h>
#include <qdir.h>
#include <qfile.h>
#include <qloggingcategory.h>
#include <qtextstream.h>

#include <algorithm>

#include "core/toaster.hpp"
#include "util/i18n.hpp"

namespace {

Q_LOGGING_CATEGORY(lcSessionManager, "helysium.services.sessionmanager", QtInfoMsg)

} // namespace

namespace helysium::shell::services {

using Qt::StringLiterals::operator""_s;
using util::i18n::mark;

namespace {

const QString k_loginService = u"org.freedesktop.login1"_s;
const QString k_loginPath = u"/org/freedesktop/login1"_s;
const QString k_loginIface = u"org.freedesktop.login1.Manager"_s;
const QString k_sessionIface = u"org.freedesktop.login1.Session"_s;

const QString k_sleepConfigService = u"org.helysium.SleepConfig"_s;
const QString k_sleepConfigPath = u"/org/helysium/SleepConfig"_s;
const QString k_sleepConfigIface = u"org.helysium.SleepConfig"_s;

} // namespace

SessionManager::SessionManager(QObject* parent)
    : QObject(parent) {
    m_sleepPendingGuard.setSingleShot(true);
    connect(&m_sleepPendingGuard, &QTimer::timeout, this, &SessionManager::handleSleepPendingTimeout);

    auto bus = getSystemBus();
    if (!bus)
        return;

    bool ok = bus->connect(
        k_loginService, k_loginPath, k_loginIface, u"PrepareForSleep"_s, this, SLOT(handlePrepareForSleep(bool)));
    if (!ok)
        qCWarning(lcSessionManager) << "Failed to connect to PrepareForSleep signal:" << bus->lastError().message();

    auto sessionMsg = QDBusMessage::createMethodCall(k_loginService, k_loginPath, k_loginIface, u"GetSession"_s);
    sessionMsg.setArguments({ u"auto"_s });
    const QDBusReply<QDBusObjectPath> sessionReply = bus->call(sessionMsg);
    if (!sessionReply.isValid()) {
        qCWarning(lcSessionManager) << "Failed to get session path:" << sessionReply.error().message();
        return;
    }
    m_sessionPath = sessionReply.value().path();

    ok = bus->connect(k_loginService, m_sessionPath, k_sessionIface, u"Lock"_s, this, SLOT(handleLockRequested()));
    if (!ok)
        qCWarning(lcSessionManager) << "Failed to connect to Lock signal:" << bus->lastError().message();

    ok = bus->connect(k_loginService, m_sessionPath, k_sessionIface, u"Unlock"_s, this, SLOT(handleUnlockRequested()));
    if (!ok)
        qCWarning(lcSessionManager) << "Failed to connect to Unlock signal:" << bus->lastError().message();
}

bool SessionManager::exec(const QStringList& command) {
    if (command.isEmpty()) {
        return false;
    }

    static const QHash<QString, void (SessionManager::*)()> k_cmds = {
        { u"logout"_s, &SessionManager::logout },
        { u"suspend"_s, &SessionManager::suspend },
        { u"suspendthenhibernate"_s, &SessionManager::suspendThenHibernate },
        { u"hibernate"_s, &SessionManager::hibernate },
        { u"poweroff"_s, &SessionManager::poweroff },
        { u"reboot"_s, &SessionManager::reboot },
    };

    auto cmd = command.first();
    // Alias systemctl and loginctl to raw dbus calls (only match exact command)
    if ((cmd == u"systemctl"_s || cmd == u"loginctl"_s) && command.size() == 2)
        cmd = command.at(1);
    if (cmd == u"loginctl"_s && command.size() == 3 && command.at(1) == u"terminate-user"_s && command.at(2).isEmpty())
        cmd = u"logout"_s; // Manual alias `loginctl terminate-user ''` -> logout

    // Normalise command
    cmd = cmd.remove(u'-').remove(u'_').toLower();

    const auto methodPtr = k_cmds.value(cmd, nullptr);
    if (methodPtr) {
        (this->*methodPtr)();
        return true;
    }

    return false;
}

void SessionManager::logout() {
    callSession(u"Terminate"_s);
}

int SessionManager::normalizeSuspendHibernateDelay(int delayMinutes) {
    if (delayMinutes <= 0)
        return 0;
    return std::clamp(delayMinutes, 5, 240);
}

void SessionManager::setSleepPending(bool pending) {
    if (m_sleepPending == pending)
        return;
    m_sleepPending = pending;
    emit sleepPendingChanged();
}

void SessionManager::suspend() {
    callManager(u"Suspend"_s);
}

void SessionManager::suspendWithConfiguredDelay(int delayMinutes) {
    if (m_sleepPending)
        return;

    const int normalized = normalizeSuspendHibernateDelay(delayMinutes);
    if (normalized == 0) {
        // Delayed hibernation disabled: invoke login1.Suspend directly without privileged helper.
        suspend();
        return;
    }

    auto bus = getSystemBus();
    if (!bus) {
        Toaster::instance()->toast(mark(u"Suspend failed"_s),
            mark(u"Could not connect to system D-Bus. Retry or disable delayed hibernation."_s), u"error"_s,
            Toast::Type::Error);
        return;
    }

    const quint64 reqSeq = ++m_sleepRequestSeq;
    m_inSleepCycle = false;
    setSleepPending(true);
    m_sleepPendingGuard.start(kSleepPendingGuardMs);

    auto msg = QDBusMessage::createMethodCall(
        k_sleepConfigService, k_sleepConfigPath, k_sleepConfigIface, u"SuspendWithHibernateDelay"_s);
    msg.setArguments({ static_cast<quint32>(normalized) });

    const auto* watcher = new QDBusPendingCallWatcher(bus->asyncCall(msg), this);
    connect(watcher, &QDBusPendingCallWatcher::finished, this, [this, reqSeq](QDBusPendingCallWatcher* self) {
        const QDBusPendingReply<> reply = *self;
        if (reqSeq == m_sleepRequestSeq && reply.isError() && !m_inSleepCycle) {
            m_sleepPendingGuard.stop();
            setSleepPending(false);
            const QString errName = reply.error().name();
            const QString errMsg = reply.error().message();
            qCWarning(lcSessionManager) << "SuspendWithHibernateDelay failed:" << errName << errMsg;

            // Never silently fall back to plain suspend when delayed hibernation was requested.
            if (errName == u"org.helysium.SleepConfig.Error.Unauthorized"_s) {
                Toaster::instance()->toast(mark(u"Suspend refused"_s),
                    mark(u"Authorization denied by Polkit. Retry from an active local session."_s), u"lock"_s,
                    Toast::Type::Error);
            } else if (errName == u"org.helysium.SleepConfig.Error.Inhibited"_s) {
                Toaster::instance()->toast(mark(u"Suspend blocked"_s),
                    mark(u"Another application is currently inhibiting sleep. Close it and retry."_s), u"warning"_s,
                    Toast::Type::Warning);
            } else if (errName == u"org.helysium.SleepConfig.Error.HibernateUnavailable"_s) {
                Toaster::instance()->toast(mark(u"Delayed hibernation unavailable"_s),
                    mark(u"Hibernation is not configured on this system. Disable the delay in Settings or configure swap."_s),
                    u"warning"_s, Toast::Type::Warning);
            } else if (errName == u"org.helysium.SleepConfig.Error.Busy"_s) {
                Toaster::instance()->toast(mark(u"Suspend busy"_s),
                    mark(u"A sleep transition is already in progress."_s), u"warning"_s, Toast::Type::Warning);
            } else {
                Toaster::instance()->toast(mark(u"Suspend failed"_s),
                    mark(u"Delayed hibernation helper failed. Retry or disable delayed hibernation in Settings."_s),
                    u"error"_s, Toast::Type::Error);
            }
        }
        self->deleteLater();
    });
    // NOLINTNEXTLINE(clang-analyzer-cplusplus.NewDeleteLeaks) watcher is parented and self-deletes
}

QString SessionManager::detectAdminSleepOverride() const {
    const QDir dir(u"/etc/systemd/sleep.conf.d"_s);
    if (!dir.exists())
        return {};

    QStringList entries = dir.entryList({ u"*.conf"_s }, QDir::Files | QDir::Readable, QDir::Name);
    for (const QString& name : entries) {
        if (name < u"50-helysium.conf"_s)
            continue;
        QFile f(dir.filePath(name));
        if (!f.open(QIODevice::ReadOnly | QIODevice::Text))
            continue;
        QTextStream in(&f);
        while (!in.atEnd()) {
            const QString line = in.readLine().trimmed();
            if (line.startsWith(u'#') || line.startsWith(u';'))
                continue;
            if (line.startsWith(u"HibernateDelaySec="_s))
                return name;
        }
    }
    return {};
}

void SessionManager::suspendThenHibernate() {
    if (queryHibernateAvailable()) {
        callManager(u"SuspendThenHibernate"_s);
    } else {
        // Fall back to suspend when no hibernate
        qCInfo(lcSessionManager) << "SuspendThenHibernate unavailable, falling back to suspend";
        callManager(u"Suspend"_s);
    }
}

void SessionManager::hibernate() {
    if (queryHibernateAvailable()) {
        callManager(u"Hibernate"_s);
    } else {
        qCWarning(lcSessionManager) << "Hibernate unavailable, ignoring hibernate request";

        Toaster::instance()->toast(mark(u"Hibernate failed"_s), mark(u"Enable hibernation to use this feature."_s),
            u"warning"_s, Toast::Type::Warning);
    }
}

void SessionManager::poweroff() {
    callManager(u"PowerOff"_s);
}

void SessionManager::reboot() {
    callManager(u"Reboot"_s);
}

std::optional<QDBusConnection> SessionManager::getSystemBus() {
    auto bus = QDBusConnection::systemBus();
    if (!bus.isConnected()) {
        qCWarning(lcSessionManager) << "Failed to connect to system bus:" << bus.lastError().message();
        return std::nullopt;
    }
    return bus;
}

bool SessionManager::queryHibernateAvailable() {
    auto bus = getSystemBus();
    if (!bus)
        return false;

    const auto hibernateMsg =
        QDBusMessage::createMethodCall(k_loginService, k_loginPath, k_loginIface, u"CanHibernate"_s);
    const QDBusReply<QString> hibernateReply = bus->call(hibernateMsg);
    if (!hibernateReply.isValid()) {
        qCWarning(lcSessionManager) << "Failed to query hibernate support:" << hibernateReply.error().message();
    } else {
        const auto state = hibernateReply.value();
        return state == u"yes"_s || state == u"challenge"_s;
    }

    return false;
}

void SessionManager::call(const QString& path, const QString& iface, const QString& method, const QVariantList& args) {
    auto bus = getSystemBus();
    if (!bus)
        return;

    auto msg = QDBusMessage::createMethodCall(k_loginService, path, iface, method);
    msg.setArguments(args);

    const auto* watcher = new QDBusPendingCallWatcher(bus->asyncCall(msg), this);
    connect(watcher, &QDBusPendingCallWatcher::finished, this, [method](QDBusPendingCallWatcher* self) {
        const QDBusPendingReply<> reply = *self;
        if (reply.isError())
            qCWarning(lcSessionManager) << "Call to" << method << "failed:" << reply.error().message();
        self->deleteLater();
    });
    // NOLINTNEXTLINE(clang-analyzer-cplusplus.NewDeleteLeaks) watcher is parented and self-deletes
}

void SessionManager::callManager(const QString& method) {
    call(k_loginPath, k_loginIface, method, { /* interactive = */ true });
}

void SessionManager::callSession(const QString& method) {
    if (m_sessionPath.isEmpty()) {
        qCWarning(lcSessionManager) << "Cannot call" << method << "- no session path";
        return;
    }

    call(m_sessionPath, k_sessionIface, method);
}

void SessionManager::handleSleepPendingTimeout() {
    if (!m_inSleepCycle)
        setSleepPending(false);
}

void SessionManager::handlePrepareForSleep(bool sleep) {
    if (sleep) {
        m_inSleepCycle = true;
        m_sleepPendingGuard.stop();
        emit aboutToSleep();
    } else {
        m_inSleepCycle = false;
        m_sleepPendingGuard.stop();
        setSleepPending(false);
        emit resumed();
    }
}

void SessionManager::handleLockRequested() {
    emit lockRequested();
}

void SessionManager::handleUnlockRequested() {
    emit unlockRequested();
}

} // namespace helysium::shell::services
