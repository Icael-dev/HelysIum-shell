#pragma once

#include <qdbusconnection.h>
#include <qobject.h>
#include <qqmlintegration.h>
#include <qstring.h>
#include <qstringlist.h>
#include <qtimer.h>
#include <qvariant.h>

#include <optional>

namespace helysium::shell::services {

class SessionManager : public QObject {
    Q_OBJECT
    QML_ELEMENT
    QML_SINGLETON
    Q_PROPERTY(bool sleepPending READ sleepPending NOTIFY sleepPendingChanged)

public:
    explicit SessionManager(QObject* parent = nullptr);

    [[nodiscard]] bool sleepPending() const {
        return m_sleepPending;
    }

    Q_INVOKABLE void logout();
    Q_INVOKABLE void suspend();
    Q_INVOKABLE void suspendWithConfiguredDelay(int delayMinutes);
    Q_INVOKABLE void suspendThenHibernate();
    Q_INVOKABLE void hibernate();
    Q_INVOKABLE void poweroff();
    Q_INVOKABLE void reboot();

    Q_INVOKABLE bool exec(const QStringList& command);
    Q_INVOKABLE [[nodiscard]] QString detectAdminSleepOverride() const;
    Q_INVOKABLE [[nodiscard]] static int normalizeSuspendHibernateDelay(int delayMinutes);

signals:
    void sleepPendingChanged();
    void aboutToSleep();
    void resumed();
    void lockRequested();
    void unlockRequested();

private slots:
    void handlePrepareForSleep(bool sleep);
    void handleLockRequested();
    void handleUnlockRequested();
    void handleSleepPendingTimeout();

private:
    static constexpr int kSleepPendingGuardMs = 25000;

    [[nodiscard]] static std::optional<QDBusConnection> getSystemBus();
    [[nodiscard]] static bool queryHibernateAvailable();
    void setSleepPending(bool pending);
    void call(const QString& path, const QString& iface, const QString& method, const QVariantList& args = {});
    void callManager(const QString& method);
    void callSession(const QString& method);

    QString m_sessionPath;
    QTimer m_sleepPendingGuard;
    quint64 m_sleepRequestSeq = 0;
    bool m_sleepPending = false;
    bool m_inSleepCycle = false;
};

} // namespace helysium::shell::services
