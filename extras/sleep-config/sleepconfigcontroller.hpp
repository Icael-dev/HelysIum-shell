#pragma once

#include <qstring.h>
#include <qtypes.h>

#include <functional>
#include <optional>

namespace helysium::sleepconfig {

enum class State {
    Idle,
    Armed,
    Sleeping,
};

enum class SleepTargetState {
    Inactive,
    Active,
    Unknown,
};

struct CallResult {
    bool ok = true;
    QString errorName;
    QString errorMessage;

    static CallResult success() {
        return {};
    }

    static CallResult failure(QString name, QString msg) {
        return { false, std::move(name), std::move(msg) };
    }
};

class SystemBackend {
public:
    virtual ~SystemBackend() = default;

    [[nodiscard]] virtual SleepTargetState querySleepTargetState() = 0;
    [[nodiscard]] virtual bool checkPolkitAuthorization(const QString& sender, const QString& actionId) = 0;
    [[nodiscard]] virtual std::optional<int> countDistinctActiveSessionUids() = 0;
    [[nodiscard]] virtual QString queryCanSuspendThenHibernate() = 0;
    [[nodiscard]] virtual QString queryBlockInhibited() = 0;
    [[nodiscard]] virtual quint64 queryInhibitDelayMaxUSec() = 0;
    [[nodiscard]] virtual CallResult callSuspendThenHibernateWithFlags(quint64 flags) = 0;
};

class SleepConfigController {
public:
    static constexpr quint32 kMinDelayMinutes = 5;
    static constexpr quint32 kMaxDelayMinutes = 240;
    static constexpr quint64 kGuardMarginMs = 15000;
    static constexpr quint64 kMaxGuardTimeoutMs = 3600000; // 1 hour upper bound (safely below INT_MAX)
    static constexpr quint64 kUnknownRetryIntervalMs = 15000;
    static constexpr int kMaxUnknownGuardRetries = 3;
    static constexpr const char* kDropInFileName = "50-helysium.conf";
    static constexpr const char* kManagedHeader = "# Managed by org.helysium.SleepConfig";

    static constexpr const char* kErrBusy = "org.helysium.SleepConfig.Error.Busy";
    static constexpr const char* kErrInvalidArgs = "org.helysium.SleepConfig.Error.InvalidArgs";
    static constexpr const char* kErrUnauthorized = "org.helysium.SleepConfig.Error.Unauthorized";
    static constexpr const char* kErrHibernateUnavailable = "org.helysium.SleepConfig.Error.HibernateUnavailable";
    static constexpr const char* kErrInhibited = "org.helysium.SleepConfig.Error.Inhibited";
    static constexpr const char* kErrIoError = "org.helysium.SleepConfig.Error.IoError";
    static constexpr const char* kErrSleepFailed = "org.helysium.SleepConfig.Error.SleepFailed";

    using GuardTimerStarter = std::function<void(quint64 timeoutMs)>;
    using GuardTimerStopper = std::function<void()>;

    SleepConfigController(SystemBackend& backend, QString dropInDir, GuardTimerStarter startGuard,
        GuardTimerStopper stopGuard);

    void recoverOnStartup();

    [[nodiscard]] QString canSuspendThenHibernate(const QString& sender);
    [[nodiscard]] CallResult suspendWithHibernateDelay(const QString& sender, quint32 delayMinutes);

    void onPrepareForSleep(bool start);
    void onGuardTimeout();

    [[nodiscard]] State state() const {
        return m_state;
    }

    [[nodiscard]] bool writeDropInAtomic(quint32 delayMinutes, QString& errOut) const;
    bool removeManagedDropIn() const;
    [[nodiscard]] bool hasManagedDropIn() const;

    [[nodiscard]] static bool blockInhibitedContainsSleep(const QString& blockInhibited);
    [[nodiscard]] static quint64 computeGuardTimeoutMs(quint64 inhibitDelayMaxUSec);

private:
    SystemBackend& m_backend;
    QString m_dropInDir;
    GuardTimerStarter m_startGuard;
    GuardTimerStopper m_stopGuard;
    State m_state = State::Idle;
    int m_unknownGuardRetries = 0;
};

} // namespace helysium::sleepconfig
