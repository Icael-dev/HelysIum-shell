#include "sleepconfigcontroller.hpp"

#include <qcoreapplication.h>
#include <qdbusargument.h>
#include <qdbusconnection.h>
#include <qdbuscontext.h>
#include <qdbuserror.h>
#include <qdbusmessage.h>
#include <qdbusmetatype.h>
#include <qdbusextratypes.h>
#include <qdbusreply.h>
#include <qset.h>
#include <qtimer.h>

#include <algorithm>
#include <iostream>
#include <limits>

using Qt::StringLiterals::operator""_s;
using helysium::sleepconfig::CallResult;
using helysium::sleepconfig::SleepConfigController;
using helysium::sleepconfig::SleepTargetState;
using helysium::sleepconfig::State;
using helysium::sleepconfig::SystemBackend;

struct PolkitSubject {
    QString kind;
    QVariantMap details;
};
Q_DECLARE_METATYPE(PolkitSubject)

struct PolkitAuthResult {
    bool isAuthorized = false;
    bool isChallenge = false;
    QMap<QString, QString> details;
};
Q_DECLARE_METATYPE(PolkitAuthResult)

struct LoginSessionInfo {
    QString sessionId;
    quint32 uid = 0;
    QString userName;
    QString seatId;
    QDBusObjectPath path;
};
Q_DECLARE_METATYPE(LoginSessionInfo)

QDBusArgument& operator<<(QDBusArgument& arg, const PolkitSubject& s) {
    arg.beginStructure();
    arg << s.kind << s.details;
    arg.endStructure();
    return arg;
}

const QDBusArgument& operator>>(const QDBusArgument& arg, PolkitSubject& s) {
    arg.beginStructure();
    arg >> s.kind >> s.details;
    arg.endStructure();
    return arg;
}

QDBusArgument& operator<<(QDBusArgument& arg, const PolkitAuthResult& r) {
    arg.beginStructure();
    arg << r.isAuthorized << r.isChallenge << r.details;
    arg.endStructure();
    return arg;
}

const QDBusArgument& operator>>(const QDBusArgument& arg, PolkitAuthResult& r) {
    arg.beginStructure();
    arg >> r.isAuthorized >> r.isChallenge >> r.details;
    arg.endStructure();
    return arg;
}

QDBusArgument& operator<<(QDBusArgument& arg, const LoginSessionInfo& info) {
    arg.beginStructure();
    arg << info.sessionId << info.uid << info.userName << info.seatId << info.path;
    arg.endStructure();
    return arg;
}

const QDBusArgument& operator>>(const QDBusArgument& arg, LoginSessionInfo& info) {
    arg.beginStructure();
    arg >> info.sessionId >> info.uid >> info.userName >> info.seatId >> info.path;
    arg.endStructure();
    return arg;
}

namespace {

const QString kBusName = u"org.helysium.SleepConfig"_s;
const QString kObjectPath = u"/org/helysium/SleepConfig"_s;
const QString kDropInDir = u"/run/systemd/sleep.conf.d"_s;

const QString kLoginService = u"org.freedesktop.login1"_s;
const QString kLoginPath = u"/org/freedesktop/login1"_s;
const QString kLoginIface = u"org.freedesktop.login1.Manager"_s;

const QString kSystemdService = u"org.freedesktop.systemd1"_s;
const QString kSystemdPath = u"/org/freedesktop/systemd1"_s;
const QString kSystemdIface = u"org.freedesktop.systemd1.Manager"_s;
const QString kSystemdUnitIface = u"org.freedesktop.systemd1.Unit"_s;
const QString kPropertiesIface = u"org.freedesktop.DBus.Properties"_s;

const QString kPolkitService = u"org.freedesktop.PolicyKit1"_s;
const QString kPolkitPath = u"/org/freedesktop/PolicyKit1/Authority"_s;
const QString kPolkitIface = u"org.freedesktop.PolicyKit1.Authority"_s;

constexpr int kIdleExitMs = 30000;

class RealDbusBackend final : public SystemBackend {
public:
    explicit RealDbusBackend(QDBusConnection bus)
        : m_bus(std::move(bus)) {}

    SleepTargetState querySleepTargetState() override {
        auto getUnit = QDBusMessage::createMethodCall(kSystemdService, kSystemdPath, kSystemdIface, u"GetUnit"_s);
        getUnit.setArguments({ u"sleep.target"_s });
        const QDBusReply<QDBusObjectPath> unitReply = m_bus.call(getUnit);
        if (!unitReply.isValid()) {
            // If sleep.target is not loaded at all, it is inactive; any other D-Bus error is Unknown.
            return unitReply.error().name() == u"org.freedesktop.systemd1.NoSuchUnit"_s
                ? SleepTargetState::Inactive
                : SleepTargetState::Unknown;
        }

        auto propMsg = QDBusMessage::createMethodCall(
            kSystemdService, unitReply.value().path(), kPropertiesIface, u"Get"_s);
        propMsg.setArguments({ kSystemdUnitIface, u"ActiveState"_s });
        const QDBusReply<QDBusVariant> stateReply = m_bus.call(propMsg);
        if (!stateReply.isValid())
            return SleepTargetState::Unknown;

        return stateReply.value().variant().toString() == u"inactive"_s
            ? SleepTargetState::Inactive
            : SleepTargetState::Active;
    }

    bool checkPolkitAuthorization(const QString& sender, const QString& actionId) override {
        PolkitSubject subject;
        subject.kind = u"system-bus-name"_s;
        subject.details.insert(u"name"_s, sender);

        QMap<QString, QString> details;
        auto msg = QDBusMessage::createMethodCall(kPolkitService, kPolkitPath, kPolkitIface, u"CheckAuthorization"_s);
        // flags = 0 (None): strictly non-interactive, never triggers an admin password dialog.
        msg.setArguments({
            QVariant::fromValue(subject),
            actionId,
            QVariant::fromValue(details),
            quint32(0),
            QString(),
        });

        const QDBusReply<PolkitAuthResult> reply = m_bus.call(msg);
        if (!reply.isValid())
            return false;
        return reply.value().isAuthorized;
    }

    std::optional<int> countDistinctActiveSessionUids() override {
        auto msg = QDBusMessage::createMethodCall(kLoginService, kLoginPath, kLoginIface, u"ListSessions"_s);
        const QDBusReply<QList<LoginSessionInfo>> reply = m_bus.call(msg);
        if (!reply.isValid())
            return std::nullopt;

        QSet<quint32> uids;
        for (const LoginSessionInfo& info : reply.value()) {
            auto propMsg = QDBusMessage::createMethodCall(
                kLoginService, info.path.path(), kPropertiesIface, u"Get"_s);
            propMsg.setArguments({ u"org.freedesktop.login1.Session"_s, u"State"_s });
            const QDBusReply<QDBusVariant> stateReply = m_bus.call(propMsg);
            const QString st = stateReply.isValid() ? stateReply.value().variant().toString() : u"active"_s;
            if (st == u"active"_s || st == u"online"_s)
                uids.insert(info.uid);
        }
        return static_cast<int>(uids.size());
    }

    QString queryCanSuspendThenHibernate() override {
        auto msg = QDBusMessage::createMethodCall(
            kLoginService, kLoginPath, kLoginIface, u"CanSuspendThenHibernate"_s);
        const QDBusReply<QString> reply = m_bus.call(msg);
        return reply.isValid() ? reply.value() : QString();
    }

    QString queryBlockInhibited() override {
        auto msg = QDBusMessage::createMethodCall(kLoginService, kLoginPath, kPropertiesIface, u"Get"_s);
        msg.setArguments({ kLoginIface, u"BlockInhibited"_s });
        const QDBusReply<QDBusVariant> reply = m_bus.call(msg);
        return reply.isValid() ? reply.value().variant().toString() : QString();
    }

    quint64 queryInhibitDelayMaxUSec() override {
        auto msg = QDBusMessage::createMethodCall(kLoginService, kLoginPath, kPropertiesIface, u"Get"_s);
        msg.setArguments({ kLoginIface, u"InhibitDelayMaxUSec"_s });
        const QDBusReply<QDBusVariant> reply = m_bus.call(msg);
        return reply.isValid() ? reply.value().variant().toULongLong() : 5000000ULL;
    }

    CallResult callSuspendThenHibernateWithFlags(quint64 flags) override {
        auto msg = QDBusMessage::createMethodCall(
            kLoginService, kLoginPath, kLoginIface, u"SuspendThenHibernateWithFlags"_s);
        msg.setArguments({ flags });
        const QDBusMessage reply = m_bus.call(msg);
        if (reply.type() == QDBusMessage::ErrorMessage) {
            return CallResult::failure(QString::fromLatin1(SleepConfigController::kErrSleepFailed),
                reply.errorMessage());
        }
        return CallResult::success();
    }

private:
    QDBusConnection m_bus;
};

class SleepConfigAdaptor final : public QObject, protected QDBusContext {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.helysium.SleepConfig")

public:
    SleepConfigAdaptor(SleepConfigController& controller, QTimer& idleTimer, QObject* parent = nullptr)
        : QObject(parent)
        , m_controller(controller)
        , m_idleTimer(idleTimer) {}

public slots:
    Q_SCRIPTABLE QString CanSuspendThenHibernate() {
        m_idleTimer.stop();
        const QString sender = message().service();
        const QString result = m_controller.canSuspendThenHibernate(sender);
        if (m_controller.state() == State::Idle)
            m_idleTimer.start(kIdleExitMs);
        return result;
    }

    Q_SCRIPTABLE void SuspendWithHibernateDelay(quint32 delayMinutes) {
        m_idleTimer.stop();
        const QString sender = message().service();
        const CallResult res = m_controller.suspendWithHibernateDelay(sender, delayMinutes);
        if (!res.ok) {
            sendErrorReply(res.errorName, res.errorMessage);
        }
        if (m_controller.state() == State::Idle)
            m_idleTimer.start(kIdleExitMs);
    }

    void handlePrepareForSleep(bool start) {
        m_controller.onPrepareForSleep(start);
        if (m_controller.state() == State::Idle)
            m_idleTimer.start(kIdleExitMs);
        else
            m_idleTimer.stop();
    }

private:
    SleepConfigController& m_controller;
    QTimer& m_idleTimer;
};

} // namespace

int main(int argc, char* argv[]) {
    QCoreApplication app(argc, argv);

    qDBusRegisterMetaType<PolkitSubject>();
    qDBusRegisterMetaType<PolkitAuthResult>();
    qDBusRegisterMetaType<QMap<QString, QString>>();
    qDBusRegisterMetaType<LoginSessionInfo>();
    qDBusRegisterMetaType<QList<LoginSessionInfo>>();

    QDBusConnection bus = QDBusConnection::systemBus();
    if (!bus.isConnected()) {
        std::cerr << "Failed to connect to system D-Bus: " << bus.lastError().message().toStdString() << '\n';
        return 1;
    }

    QTimer guardTimer;
    guardTimer.setSingleShot(true);

    QTimer idleTimer;
    idleTimer.setSingleShot(true);

    RealDbusBackend backend(bus);
    SleepConfigController controller(
        backend,
        kDropInDir,
        [&guardTimer](quint64 timeoutMs) {
            const quint64 bounded = std::clamp<quint64>(
                timeoutMs, SleepConfigController::kGuardMarginMs,
                std::min<quint64>(SleepConfigController::kMaxGuardTimeoutMs,
                    static_cast<quint64>(std::numeric_limits<int>::max())));
            guardTimer.start(static_cast<int>(bounded));
        },
        [&guardTimer]() { guardTimer.stop(); });

    controller.recoverOnStartup();

    SleepConfigAdaptor adaptor(controller, idleTimer);

    QObject::connect(&guardTimer, &QTimer::timeout, &adaptor, [&controller, &idleTimer]() {
        controller.onGuardTimeout();
        if (controller.state() == State::Idle)
            idleTimer.start(kIdleExitMs);
    });

    QObject::connect(&idleTimer, &QTimer::timeout, &app, [&controller, &app]() {
        if (controller.state() == State::Idle)
            app.quit();
    });

    bus.connect(kLoginService, kLoginPath, kLoginIface, u"PrepareForSleep"_s, &adaptor,
        SLOT(handlePrepareForSleep(bool)));

    // Register D-Bus object BEFORE claiming the bus name so queued activation calls never hit UnknownObject.
    if (!bus.registerObject(kObjectPath, &adaptor, QDBusConnection::ExportScriptableSlots)) {
        std::cerr << "Failed to register D-Bus object " << kObjectPath.toStdString() << '\n';
        return 1;
    }

    if (!bus.registerService(kBusName)) {
        bus.unregisterObject(kObjectPath);
        std::cerr << "Failed to register D-Bus service " << kBusName.toStdString() << ": "
                  << bus.lastError().message().toStdString() << '\n';
        return 1;
    }

    if (controller.state() == State::Idle)
        idleTimer.start(kIdleExitMs);

    return app.exec();
}

#include "main.moc"
