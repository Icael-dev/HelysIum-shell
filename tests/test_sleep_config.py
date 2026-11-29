import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXTRAS_SLEEP_DIR = REPO_ROOT / "extras" / "sleep-config"
PACKAGING_DIR = REPO_ROOT / "packaging" / "arch"


HARNESS_CPP = r"""
#include "sleepconfigcontroller.hpp"

#include <qdir.h>
#include <qfile.h>
#include <qset.h>

#include <cassert>
#include <iostream>
#include <sys/stat.h>
#include <unistd.h>

using Qt::StringLiterals::operator""_s;
using namespace helysium::sleepconfig;

class MockBackend final : public SystemBackend {
public:
    bool sleepTargetInactive = true;
    QSet<QString> deniedActions;
    QStringList checkedActions;
    int activeUids = 1;
    QString canStatus = u"yes"_s;
    QString blockInhibited;
    quint64 inhibitDelayMaxUSec = 5000000ULL;
    CallResult sleepCallResult = CallResult::success();
    int sleepCalls = 0;
    quint64 lastFlags = 999;

    bool isSleepTargetInactive() override {
        return sleepTargetInactive;
    }
    bool checkPolkitAuthorization(const QString&, const QString& actionId) override {
        checkedActions.append(actionId);
        return !deniedActions.contains(actionId);
    }
    int countDistinctActiveSessionUids() override {
        return activeUids;
    }
    QString queryCanSuspendThenHibernate() override {
        return canStatus;
    }
    QString queryBlockInhibited() override {
        return blockInhibited;
    }
    quint64 queryInhibitDelayMaxUSec() override {
        return inhibitDelayMaxUSec;
    }
    CallResult callSuspendThenHibernateWithFlags(quint64 flags) override {
        ++sleepCalls;
        lastFlags = flags;
        return sleepCallResult;
    }
};

int main(int argc, char* argv[]) {
    assert(argc == 2);
    const QString baseDir = QString::fromLocal8Bit(argv[1]);

    // 1. Bounds: 0, 4, 241 rejected; 5, 15, 240 accepted
    {
        MockBackend b;
        quint64 guardMs = 0;
        bool guardRunning = false;
        SleepConfigController c(
            b, baseDir + u"/t1"_s,
            [&](quint64 ms) { guardMs = ms; guardRunning = true; },
            [&]() { guardRunning = false; });

        for (quint32 bad : { 0u, 4u, 241u }) {
            const auto r = c.suspendWithHibernateDelay(u":1.42"_s, bad);
            assert(!r.ok && r.errorName == QString::fromLatin1(SleepConfigController::kErrInvalidArgs));
            assert(!c.hasManagedDropIn());
        }

        for (quint32 good : { 5u, 15u, 240u }) {
            const auto r = c.suspendWithHibernateDelay(u":1.42"_s, good);
            assert(r.ok);
            assert(c.state() == State::Armed);
            assert(guardRunning && guardMs == 20000ULL);
            assert(b.lastFlags == 0ULL);
            assert(c.hasManagedDropIn());

            // Check permissions 0644 and exact content
            const QString filePath = baseDir + u"/t1/50-helysium.conf"_s;
            struct stat st {};
            assert(::lstat(filePath.toUtf8().constData(), &st) == 0);
            assert((st.st_mode & 0777) == 0644);
            QFile f(filePath);
            assert(f.open(QIODevice::ReadOnly));
            const QByteArray body = f.readAll();
            assert(body.contains("# Managed by org.helysium.SleepConfig\n[Sleep]\nHibernateDelaySec="));
            assert(body.contains(QByteArray::number(static_cast<qulonglong>(good) * 60ULL) + "s\n"));

            // Concurrent call while Armed must return Busy
            const auto busy = c.suspendWithHibernateDelay(u":1.99"_s, 10);
            assert(!busy.ok && busy.errorName == QString::fromLatin1(SleepConfigController::kErrBusy));

            // PrepareForSleep(false) in Armed must NOT clean up prematurely
            c.onPrepareForSleep(false);
            assert(c.state() == State::Armed);
            assert(c.hasManagedDropIn());

            // PrepareForSleep(true) -> Sleeping (guard stops)
            c.onPrepareForSleep(true);
            assert(c.state() == State::Sleeping);
            assert(!guardRunning);
            assert(c.hasManagedDropIn());

            // Concurrent call while Sleeping must return Busy
            const auto busy2 = c.suspendWithHibernateDelay(u":1.99"_s, 10);
            assert(!busy2.ok && busy2.errorName == QString::fromLatin1(SleepConfigController::kErrBusy));

            // PrepareForSleep(false) in Sleeping -> cleanup & Idle
            c.onPrepareForSleep(false);
            assert(c.state() == State::Idle);
            assert(!c.hasManagedDropIn());
        }
    }

    // 2. All 7 values of CanSuspendThenHibernate(): ONLY "yes" accepted
    {
        for (const QString& val : { u"na"_s, u"no"_s, u"challenge"_s, u"inhibited"_s,
                 u"inhibitor-blocked"_s, u"challenge-inhibitor-blocked"_s, u""_s }) {
            MockBackend b;
            b.canStatus = val;
            SleepConfigController c(b, baseDir + u"/t2"_s, nullptr, nullptr);
            const auto r = c.suspendWithHibernateDelay(u":1.42"_s, 15);
            assert(!r.ok);
            assert(b.sleepCalls == 0);
            assert(!c.hasManagedDropIn());
            if (val == u"na"_s)
                assert(r.errorName == QString::fromLatin1(SleepConfigController::kErrHibernateUnavailable));
            else if (val.contains(u"inhibit"_s))
                assert(r.errorName == QString::fromLatin1(SleepConfigController::kErrInhibited));
            else
                assert(r.errorName == QString::fromLatin1(SleepConfigController::kErrUnauthorized));
        }
    }

    // 3. Polkit denied for each required action (single-user & multi-user), never *-ignore-inhibit
    {
        for (const QString& act : { u"org.helysium.shell.suspend-with-delay"_s,
                 u"org.freedesktop.login1.hibernate"_s, u"org.freedesktop.login1.suspend"_s }) {
            MockBackend b;
            b.deniedActions.insert(act);
            SleepConfigController c(b, baseDir + u"/t3"_s, nullptr, nullptr);
            const auto r = c.suspendWithHibernateDelay(u":1.42"_s, 15);
            assert(!r.ok && r.errorName == QString::fromLatin1(SleepConfigController::kErrUnauthorized));
            assert(!c.hasManagedDropIn());
            for (const QString& checked : b.checkedActions)
                assert(!checked.contains(u"ignore-inhibit"_s));
        }

        for (const QString& act : { u"org.freedesktop.login1.hibernate-multiple-sessions"_s,
                 u"org.freedesktop.login1.suspend-multiple-sessions"_s }) {
            MockBackend b;
            b.activeUids = 2;
            b.deniedActions.insert(act);
            SleepConfigController c(b, baseDir + u"/t3m"_s, nullptr, nullptr);
            const auto r = c.suspendWithHibernateDelay(u":1.42"_s, 15);
            assert(!r.ok && r.errorName == QString::fromLatin1(SleepConfigController::kErrUnauthorized));
            assert(!c.hasManagedDropIn());
        }
    }

    // 4. sleep.target active -> Busy, zero write; BlockInhibited -> Inhibited, zero write
    {
        MockBackend b;
        b.sleepTargetInactive = false;
        SleepConfigController c(b, baseDir + u"/t4"_s, nullptr, nullptr);
        const auto r = c.suspendWithHibernateDelay(u":1.42"_s, 15);
        assert(!r.ok && r.errorName == QString::fromLatin1(SleepConfigController::kErrBusy));
        assert(!c.hasManagedDropIn());

        b.sleepTargetInactive = true;
        b.blockInhibited = u"shutdown:sleep"_s;
        const auto r2 = c.suspendWithHibernateDelay(u":1.42"_s, 15);
        assert(!r2.ok && r2.errorName == QString::fromLatin1(SleepConfigController::kErrInhibited));
        assert(!c.hasManagedDropIn());
    }

    // 5. Synchronous logind D-Bus failure -> immediate cleanup & Idle
    {
        MockBackend b;
        b.sleepCallResult = CallResult::failure(u"org.freedesktop.login1.OperationInProgress"_s, u"busy"_s);
        bool guardStopped = false;
        SleepConfigController c(b, baseDir + u"/t5"_s, [](quint64) {}, [&]() { guardStopped = true; });
        const auto r = c.suspendWithHibernateDelay(u":1.42"_s, 15);
        assert(!r.ok);
        assert(guardStopped);
        assert(c.state() == State::Idle);
        assert(!c.hasManagedDropIn());
    }

    // 6. Guard timeout while Armed -> cleanup & Idle
    {
        MockBackend b;
        SleepConfigController c(b, baseDir + u"/t6"_s, [](quint64) {}, []() {});
        assert(c.suspendWithHibernateDelay(u":1.42"_s, 20).ok);
        assert(c.state() == State::Armed && c.hasManagedDropIn());
        c.onGuardTimeout();
        assert(c.state() == State::Idle && !c.hasManagedDropIn());
    }

    // 7. Startup recovery with sleep.target inactive vs active
    {
        MockBackend b;
        SleepConfigController c1(b, baseDir + u"/t7"_s, nullptr, nullptr);
        QString err;
        assert(c1.writeDropInAtomic(15, err));
        assert(c1.hasManagedDropIn());

        // Active sleep.target -> keep drop-in and enter Sleeping
        b.sleepTargetInactive = false;
        c1.recoverOnStartup();
        assert(c1.state() == State::Sleeping && c1.hasManagedDropIn());

        // Inactive sleep.target -> clean up residual drop-in and enter Idle
        b.sleepTargetInactive = true;
        c1.recoverOnStartup();
        assert(c1.state() == State::Idle && !c1.hasManagedDropIn());
    }

    // 8. Symlink directory and symlink target file rejected
    {
        MockBackend b;
        const QString realDir = baseDir + u"/t8_real"_s;
        const QString linkDir = baseDir + u"/t8_link"_s;
        assert(QDir().mkpath(realDir));
        assert(::symlink(realDir.toUtf8().constData(), linkDir.toUtf8().constData()) == 0);
        SleepConfigController cDir(b, linkDir, nullptr, nullptr);
        QString err;
        assert(!cDir.writeDropInAtomic(15, err));
        assert(!QFile::exists(realDir + u"/50-helysium.conf"_s));

        const QString symTargetDir = baseDir + u"/t8_file"_s;
        assert(QDir().mkpath(symTargetDir));
        const QString victim = baseDir + u"/t8_victim.txt"_s;
        {
            QFile vf(victim);
            assert(vf.open(QIODevice::WriteOnly));
            vf.write("KEEP");
        }
        const QString targetLink = symTargetDir + u"/50-helysium.conf"_s;
        assert(::symlink(victim.toUtf8().constData(), targetLink.toUtf8().constData()) == 0);
        SleepConfigController cFile(b, symTargetDir, nullptr, nullptr);
        assert(!cFile.writeDropInAtomic(15, err));
        QFile vfCheck(victim);
        assert(vfCheck.open(QIODevice::ReadOnly));
        assert(vfCheck.readAll() == "KEEP");
    }

    std::cout << "ALL_CPP_SLEEP_CONFIG_TESTS_OK\n";
    return 0;
}
"""


class TestSleepConfigServiceAndIntegration(unittest.TestCase):
    def test_cpp_sleep_config_controller_behavioral_suite(self) -> None:
        if not shutil.which("g++") or not shutil.which("pkg-config"):
            self.skipTest("g++ or pkg-config not available")

        cflags = subprocess.check_output(["pkg-config", "--cflags", "Qt6Core"], text=True).split()
        libs = subprocess.check_output(["pkg-config", "--libs", "Qt6Core"], text=True).split()

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            harness = tmp / "harness.cpp"
            harness.write_text(HARNESS_CPP, encoding="utf-8")
            binary = tmp / "sleep_config_test"

            cmd = [
                "g++",
                "-std=c++20",
                "-fPIC",
                "-Wall",
                "-Wextra",
                "-I",
                str(EXTRAS_SLEEP_DIR),
                str(EXTRAS_SLEEP_DIR / "sleepconfigcontroller.cpp"),
                str(harness),
                "-o",
                str(binary),
                *cflags,
                *libs,
            ]
            build = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(build.returncode, 0, build.stderr)

            run = subprocess.run([str(binary), str(tmp / "work")], capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("ALL_CPP_SLEEP_CONFIG_TESTS_OK", run.stdout)

    def test_dbus_polkit_xml_and_systemd_unit_hardening(self) -> None:
        # 1. Polkit policy XML
        policy_path = PACKAGING_DIR / "org.helysium.shell.sleep-delay.policy"
        self.assertTrue(policy_path.is_file())
        policy_root = ET.parse(policy_path).getroot()
        action = policy_root.find(".//action[@id='org.helysium.shell.suspend-with-delay']")
        self.assertIsNotNone(action)
        defaults = action.find("defaults")
        self.assertIsNotNone(defaults)
        self.assertEqual(defaults.findtext("allow_any"), "no")
        self.assertEqual(defaults.findtext("allow_inactive"), "no")
        self.assertEqual(defaults.findtext("allow_active"), "yes")

        # 2. D-Bus policy XML
        dbus_conf = PACKAGING_DIR / "org.helysium.SleepConfig.conf"
        self.assertTrue(dbus_conf.is_file())
        dbus_root = ET.parse(dbus_conf).getroot()
        self.assertIsNotNone(dbus_root.find(".//policy[@user='root']/allow[@own='org.helysium.SleepConfig']"))
        self.assertIsNotNone(
            dbus_root.find(
                ".//policy[@context='default']/allow[@send_destination='org.helysium.SleepConfig']"
                "[@send_interface='org.helysium.SleepConfig'][@send_member='SuspendWithHibernateDelay']"
            )
        )

        # 3. D-Bus activation file
        dbus_svc = (PACKAGING_DIR / "org.helysium.SleepConfig.service").read_text(encoding="utf-8")
        self.assertIn("Name=org.helysium.SleepConfig", dbus_svc)
        self.assertIn("SystemdService=helysium-sleep-config.service", dbus_svc)

        # 4. systemd unit hardening
        unit = (PACKAGING_DIR / "helysium-sleep-config.service").read_text(encoding="utf-8")
        for directive in (
            "Type=dbus",
            "BusName=org.helysium.SleepConfig",
            "ExecStart=/usr/lib/helysium/helysium-sleep-config",
            "ProtectSystem=strict",
            "ProtectHome=yes",
            "PrivateTmp=yes",
            "PrivateNetwork=yes",
            "NoNewPrivileges=yes",
            "MemoryDenyWriteExecute=yes",
            "ReadWritePaths=-/run/systemd/sleep.conf.d",
            "CapabilityBoundingSet=",
        ):
            self.assertIn(directive, unit)

        # 5. PKGBUILD installs all 4 files
        pkgbuild = (PACKAGING_DIR / "PKGBUILD").read_text(encoding="utf-8")
        for dest in (
            "/usr/share/dbus-1/system-services/org.helysium.SleepConfig.service",
            "/usr/share/dbus-1/system.d/org.helysium.SleepConfig.conf",
            "/usr/lib/systemd/system/helysium-sleep-config.service",
            "/usr/share/polkit-1/actions/org.helysium.shell.sleep-delay.policy",
        ):
            self.assertIn(dest, pkgbuild)

    def test_shell_config_session_manager_and_ui_wiring(self) -> None:
        session_cfg = (REPO_ROOT / "plugin" / "src" / "HelysIum" / "Config" / "sessionconfig.hpp").read_text(
            encoding="utf-8"
        )
        self.assertIn("CONFIG_PROPERTY(int, suspendHibernateDelayMinutes, 15)", session_cfg)
        self.assertIn("CONFIG_PROPERTY(QString, suspend,", session_cfg)

        sm_cpp = (REPO_ROOT / "plugin" / "src" / "HelysIum" / "Services" / "sessionmanager.cpp").read_text(
            encoding="utf-8"
        )
        self.assertIn("org.helysium.SleepConfig", sm_cpp)
        self.assertIn("SuspendWithHibernateDelay", sm_cpp)
        self.assertIn("detectAdminSleepOverride", sm_cpp)
        # Delay 0 calls login1.Suspend directly; no pkexec or QProcess
        self.assertNotIn("pkexec", sm_cpp)
        self.assertNotIn("QProcess", sm_cpp)

        session_qml = (REPO_ROOT / "modules" / "session" / "Content.qml").read_text(encoding="utf-8")
        self.assertIn("SessionManager.suspendWithConfiguredDelay(Config.session.suspendHibernateDelayMinutes)", session_qml)
        self.assertIn("disabled: SessionManager.sleepPending", session_qml)

        services_qml = (REPO_ROOT / "modules" / "nexus" / "pages" / "ServicesPage.qml").read_text(encoding="utf-8")
        self.assertIn('Tr.tr("Power & sleep")', services_qml)
        self.assertIn("sleepDelayPresets: [0, 5, 10, 15, 20, 30, 45, 60]", services_qml)
        self.assertIn("GlobalConfig.session.suspendHibernateDelayMinutes", services_qml)
        self.assertIn("SessionManager.detectAdminSleepOverride()", services_qml)

        # Service main.cpp uses sender from QDBusContext (never client PID), flags=0
        main_cpp = (EXTRAS_SLEEP_DIR / "main.cpp").read_text(encoding="utf-8")
        self.assertIn("message().service()", main_cpp)
        self.assertIn('u"system-bus-name"_s', main_cpp)
        self.assertIn("quint32(0)", main_cpp)
        self.assertIn("SuspendThenHibernateWithFlags", main_cpp)

    def test_shell_version_is_0_1_6(self) -> None:
        version = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "0.1.6")
        pkgbuild = (PACKAGING_DIR / "PKGBUILD").read_text(encoding="utf-8")
        self.assertRegex(pkgbuild, re.compile(r"^pkgver=0\.1\.6$", re.M))
        self.assertRegex(pkgbuild, re.compile(r"^pkgrel=1$", re.M))


if __name__ == "__main__":
    unittest.main()
