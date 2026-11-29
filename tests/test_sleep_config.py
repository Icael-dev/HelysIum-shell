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
#include <limits>
#include <sys/stat.h>
#include <unistd.h>

using Qt::StringLiterals::operator""_s;
using namespace helysium::sleepconfig;

class MockBackend final : public SystemBackend {
public:
    SleepTargetState sleepTargetState = SleepTargetState::Inactive;
    SleepTargetState postSleepTargetState = SleepTargetState::Inactive;
    bool switchTargetOnSleepCall = false;
    QSet<QString> deniedActions;
    QStringList checkedActions;
    std::optional<int> activeUids = 1;
    QString canStatus = u"yes"_s;
    QString blockInhibited;
    quint64 inhibitDelayMaxUSec = 5000000ULL;
    CallResult sleepCallResult = CallResult::success();
    int sleepCalls = 0;
    quint64 lastFlags = 999;

    SleepTargetState querySleepTargetState() override {
        return sleepTargetState;
    }
    bool checkPolkitAuthorization(const QString&, const QString& actionId) override {
        checkedActions.append(actionId);
        return !deniedActions.contains(actionId);
    }
    std::optional<int> countDistinctActiveSessionUids() override {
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
        if (switchTargetOnSleepCall)
            sleepTargetState = postSleepTargetState;
        return sleepCallResult;
    }
};

int main(int argc, char* argv[]) {
    assert(argc == 2);
    const QString baseDir = QString::fromLocal8Bit(argv[1]);

    // 1. Bounds: 0, 4, 241 rejected; 5, 15, 240 accepted + full state machine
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

            const QString filePath = baseDir + u"/t1/50-helysium.conf"_s;
            struct stat st {};
            assert(::lstat(filePath.toUtf8().constData(), &st) == 0);
            assert((st.st_mode & 0777) == 0644);
            QFile f(filePath);
            assert(f.open(QIODevice::ReadOnly));
            const QByteArray body = f.readAll();
            assert(body.contains("# Managed by org.helysium.SleepConfig\n[Sleep]\nHibernateDelaySec="));
            assert(body.contains(QByteArray::number(static_cast<qulonglong>(good) * 60ULL) + "s\n"));

            // Concurrent call while Armed -> Busy
            const auto busy = c.suspendWithHibernateDelay(u":1.99"_s, 10);
            assert(!busy.ok && busy.errorName == QString::fromLatin1(SleepConfigController::kErrBusy));

            // PrepareForSleep(false) in Armed -> ignored
            c.onPrepareForSleep(false);
            assert(c.state() == State::Armed && c.hasManagedDropIn());

            // PrepareForSleep(true) -> Sleeping
            c.onPrepareForSleep(true);
            assert(c.state() == State::Sleeping && !guardRunning && c.hasManagedDropIn());

            // Concurrent call while Sleeping -> Busy
            const auto busy2 = c.suspendWithHibernateDelay(u":1.99"_s, 10);
            assert(!busy2.ok && busy2.errorName == QString::fromLatin1(SleepConfigController::kErrBusy));

            // PrepareForSleep(false) in Sleeping -> cleanup & Idle
            c.onPrepareForSleep(false);
            assert(c.state() == State::Idle && !c.hasManagedDropIn());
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
            assert(!r.ok && b.sleepCalls == 0 && !c.hasManagedDropIn());
            if (val == u"na"_s)
                assert(r.errorName == QString::fromLatin1(SleepConfigController::kErrHibernateUnavailable));
            else if (val.contains(u"inhibit"_s))
                assert(r.errorName == QString::fromLatin1(SleepConfigController::kErrInhibited));
            else
                assert(r.errorName == QString::fromLatin1(SleepConfigController::kErrUnauthorized));
        }
    }

    // 3. Polkit denied (single-user, multi-user, and E1 fail-closed ListSessions failure = nullopt)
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

        for (const std::optional<int> uidState : { std::optional<int>(2), std::optional<int>(std::nullopt) }) {
            for (const QString& act : { u"org.freedesktop.login1.hibernate-multiple-sessions"_s,
                     u"org.freedesktop.login1.suspend-multiple-sessions"_s }) {
                MockBackend b;
                b.activeUids = uidState;
                b.deniedActions.insert(act);
                SleepConfigController c(b, baseDir + u"/t3m"_s, nullptr, nullptr);
                const auto r = c.suspendWithHibernateDelay(u":1.42"_s, 15);
                assert(!r.ok && r.errorName == QString::fromLatin1(SleepConfigController::kErrUnauthorized));
                assert(!c.hasManagedDropIn());
                assert(b.checkedActions.contains(act));
            }
        }
    }

    // 4. sleep.target active/unknown -> Busy; BlockInhibited -> Inhibited
    {
        for (const SleepTargetState st : { SleepTargetState::Active, SleepTargetState::Unknown }) {
            MockBackend b;
            b.sleepTargetState = st;
            SleepConfigController c(b, baseDir + u"/t4"_s, nullptr, nullptr);
            const auto r = c.suspendWithHibernateDelay(u":1.42"_s, 15);
            assert(!r.ok && r.errorName == QString::fromLatin1(SleepConfigController::kErrBusy));
            assert(!c.hasManagedDropIn());
        }

        MockBackend b;
        b.blockInhibited = u"shutdown:sleep"_s;
        SleepConfigController c(b, baseDir + u"/t4b"_s, nullptr, nullptr);
        const auto r2 = c.suspendWithHibernateDelay(u":1.42"_s, 15);
        assert(!r2.ok && r2.errorName == QString::fromLatin1(SleepConfigController::kErrInhibited));
        assert(!c.hasManagedDropIn());
    }

    // 5. M1: Guard timer clamping for normal, zero, large, and UINT64_MAX InhibitDelayMaxUSec
    {
        assert(SleepConfigController::computeGuardTimeoutMs(0ULL) == 15000ULL);
        assert(SleepConfigController::computeGuardTimeoutMs(5000000ULL) == 20000ULL);
        assert(SleepConfigController::computeGuardTimeoutMs(60000000ULL) == 75000ULL);
        assert(SleepConfigController::computeGuardTimeoutMs(4000000000ULL) == SleepConfigController::kMaxGuardTimeoutMs);
        const quint64 extreme = SleepConfigController::computeGuardTimeoutMs(std::numeric_limits<quint64>::max());
        assert(extreme == SleepConfigController::kMaxGuardTimeoutMs);
        assert(extreme <= static_cast<quint64>(std::numeric_limits<int>::max()));
    }

    // 6. M2: D-Bus failure / NoReply handling depending on post-call sleep.target state
    {
        // 6a. Target Inactive -> cleanup & Idle
        MockBackend bInactive;
        bInactive.sleepCallResult = CallResult::failure(u"org.freedesktop.login1.OperationInProgress"_s, u"err"_s);
        bInactive.switchTargetOnSleepCall = true;
        bInactive.postSleepTargetState = SleepTargetState::Inactive;
        bool guardStopped = false;
        SleepConfigController c1(bInactive, baseDir + u"/t6a"_s, [](quint64) {}, [&]() { guardStopped = true; });
        assert(!c1.suspendWithHibernateDelay(u":1.42"_s, 15).ok);
        assert(guardStopped && c1.state() == State::Idle && !c1.hasManagedDropIn());

        // 6b. Target Active (e.g. NoReply after sleep actually started) -> keep drop-in, enter Sleeping
        MockBackend bActive;
        bActive.sleepCallResult = CallResult::failure(u"org.freedesktop.DBus.Error.NoReply"_s, u"timeout"_s);
        bActive.switchTargetOnSleepCall = true;
        bActive.postSleepTargetState = SleepTargetState::Active;
        bool guardStoppedActive = false;
        SleepConfigController c2(bActive, baseDir + u"/t6b"_s, [](quint64) {}, [&]() { guardStoppedActive = true; });
        assert(!c2.suspendWithHibernateDelay(u":1.42"_s, 15).ok);
        assert(guardStoppedActive && c2.state() == State::Sleeping && c2.hasManagedDropIn());
        c2.onPrepareForSleep(false);
        assert(c2.state() == State::Idle && !c2.hasManagedDropIn());

        // 6c. Target Unknown -> fail-safe: keep drop-in, remain Armed with bounded Unknown retries
        MockBackend bUnknown;
        bUnknown.sleepCallResult = CallResult::failure(u"org.freedesktop.DBus.Error.NoReply"_s, u"timeout"_s);
        bUnknown.switchTargetOnSleepCall = true;
        bUnknown.postSleepTargetState = SleepTargetState::Unknown;
        bool guardRunningUnknown = false;
        quint64 lastUnknownGuardMs = 0;
        SleepConfigController c3(bUnknown, baseDir + u"/t6c"_s,
            [&](quint64 ms) { guardRunningUnknown = true; lastUnknownGuardMs = ms; },
            [&]() { guardRunningUnknown = false; });
        assert(!c3.suspendWithHibernateDelay(u":1.42"_s, 15).ok);
        assert(guardRunningUnknown && c3.state() == State::Armed && c3.hasManagedDropIn());

        // C1: Unknown on guard timeout does NOT clean up prematurely; retries kMaxUnknownGuardRetries times
        for (int i = 0; i < SleepConfigController::kMaxUnknownGuardRetries; ++i) {
            c3.onGuardTimeout();
            assert(c3.state() == State::Armed && c3.hasManagedDropIn());
            assert(guardRunningUnknown && lastUnknownGuardMs == SleepConfigController::kUnknownRetryIntervalMs);
        }
        // Final timeout after bounded retries cleans up managed drop-in and returns to Idle
        c3.onGuardTimeout();
        assert(c3.state() == State::Idle && !c3.hasManagedDropIn());
    }

    // 6d. C1: Guard timeout transitions for Active, Inactive, and PrepareForSleep during Unknown retry window
    {
        // Active at guard timeout -> preserve drop-in, enter Sleeping, clean up on PrepareForSleep(false)
        MockBackend bAct;
        SleepConfigController cAct(bAct, baseDir + u"/t6d_act"_s, [](quint64) {}, []() {});
        assert(cAct.suspendWithHibernateDelay(u":1.42"_s, 15).ok);
        bAct.sleepTargetState = SleepTargetState::Active;
        cAct.onGuardTimeout();
        assert(cAct.state() == State::Sleeping && cAct.hasManagedDropIn());
        cAct.onPrepareForSleep(false);
        assert(cAct.state() == State::Idle && !cAct.hasManagedDropIn());

        // Inactive at guard timeout -> remove managed drop-in and return to Idle
        MockBackend bInact;
        SleepConfigController cInact(bInact, baseDir + u"/t6d_inact"_s, [](quint64) {}, []() {});
        assert(cInact.suspendWithHibernateDelay(u":1.42"_s, 15).ok);
        bInact.sleepTargetState = SleepTargetState::Inactive;
        cInact.onGuardTimeout();
        assert(cInact.state() == State::Idle && !cInact.hasManagedDropIn());

        // Unknown on first timeout, then PrepareForSleep(true) arrives -> Sleeping, then PrepareForSleep(false) -> Idle
        MockBackend bRec;
        bool guardRunningRec = false;
        SleepConfigController cRec(bRec, baseDir + u"/t6d_rec"_s,
            [&](quint64) { guardRunningRec = true; },
            [&]() { guardRunningRec = false; });
        assert(cRec.suspendWithHibernateDelay(u":1.42"_s, 15).ok);
        bRec.sleepTargetState = SleepTargetState::Unknown;
        cRec.onGuardTimeout();
        assert(cRec.state() == State::Armed && cRec.hasManagedDropIn() && guardRunningRec);
        cRec.onPrepareForSleep(true);
        assert(cRec.state() == State::Sleeping && cRec.hasManagedDropIn() && !guardRunningRec);
        cRec.onPrepareForSleep(false);
        assert(cRec.state() == State::Idle && !cRec.hasManagedDropIn());
    }

    // 7. Startup recovery (active, unknown, inactive, and unmanaged file preserved)
    {
        MockBackend b;
        SleepConfigController c1(b, baseDir + u"/t7"_s, nullptr, nullptr);
        QString err;
        assert(c1.writeDropInAtomic(15, err));

        b.sleepTargetState = SleepTargetState::Active;
        c1.recoverOnStartup();
        assert(c1.state() == State::Sleeping && c1.hasManagedDropIn());

        b.sleepTargetState = SleepTargetState::Unknown;
        c1.recoverOnStartup();
        assert(c1.state() == State::Sleeping && c1.hasManagedDropIn());

        b.sleepTargetState = SleepTargetState::Inactive;
        c1.recoverOnStartup();
        assert(c1.state() == State::Idle && !c1.hasManagedDropIn());

        // Unmanaged file without HelysIum header must NOT be removed
        const QString unmanagedPath = baseDir + u"/t7/50-helysium.conf"_s;
        {
            QFile uf(unmanagedPath);
            assert(uf.open(QIODevice::WriteOnly));
            uf.write("[Sleep]\nHibernateDelaySec=300s\n");
        }
        c1.recoverOnStartup();
        assert(QFile::exists(unmanagedPath));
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

    // 9. Read-only CanSuspendThenHibernate(): never triggers sleep or writes drop-in, enforces Polkit
    {
        MockBackend b;
        SleepConfigController c(b, baseDir + u"/t9"_s, nullptr, nullptr);
        assert(c.canSuspendThenHibernate(u":1.42"_s) == u"yes"_s);
        assert(b.sleepCalls == 0 && !c.hasManagedDropIn() && c.state() == State::Idle);

        b.deniedActions.insert(u"org.helysium.shell.suspend-with-delay"_s);
        assert(c.canSuspendThenHibernate(u":1.42"_s) == u"no"_s);
        b.deniedActions.clear();

        b.activeUids = std::nullopt;
        b.deniedActions.insert(u"org.freedesktop.login1.hibernate-multiple-sessions"_s);
        assert(c.canSuspendThenHibernate(u":1.42"_s) == u"no"_s);
        b.activeUids = 1;
        b.deniedActions.clear();

        b.canStatus = u"na"_s;
        assert(c.canSuspendThenHibernate(u":1.42"_s) == u"na"_s);
        b.canStatus = u"yes"_s;

        b.blockInhibited = u"sleep"_s;
        assert(c.canSuspendThenHibernate(u":1.42"_s) == u"inhibited"_s);
        b.blockInhibited.clear();

        b.sleepTargetState = SleepTargetState::Active;
        assert(c.canSuspendThenHibernate(u":1.42"_s) == u"busy"_s);
        assert(b.sleepCalls == 0 && !c.hasManagedDropIn());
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

    def test_dbus_polkit_xml_tmpfiles_and_systemd_unit_hardening(self) -> None:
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

        # 2. D-Bus policy XML (least-privilege: explicit interface + member on every send_destination rule)
        dbus_conf = PACKAGING_DIR / "org.helysium.SleepConfig.conf"
        self.assertTrue(dbus_conf.is_file())
        dbus_root = ET.parse(dbus_conf).getroot()
        self.assertIsNotNone(dbus_root.find(".//policy[@user='root']/allow[@own='org.helysium.SleepConfig']"))
        allow_send = dbus_root.findall(".//policy[@context='default']/allow[@send_destination='org.helysium.SleepConfig']")
        allowed_pairs = {(el.attrib.get("send_interface"), el.attrib.get("send_member")) for el in allow_send}
        self.assertEqual(
            allowed_pairs,
            {
                ("org.helysium.SleepConfig", "SuspendWithHibernateDelay"),
                ("org.helysium.SleepConfig", "CanSuspendThenHibernate"),
                ("org.freedesktop.DBus.Introspectable", "Introspect"),
                ("org.freedesktop.DBus.Peer", "Ping"),
            },
        )
        # Ensure no wildcard send_destination rule without explicit interface & member exists anywhere
        for el in dbus_root.findall(".//allow[@send_destination]"):
            self.assertTrue(el.attrib.get("send_interface"), "wildcard send_destination without send_interface forbidden")
            self.assertTrue(el.attrib.get("send_member"), "wildcard send_destination without send_member forbidden")

        # 3. D-Bus activation file
        dbus_svc = (PACKAGING_DIR / "org.helysium.SleepConfig.service").read_text(encoding="utf-8")
        self.assertIn("Name=org.helysium.SleepConfig", dbus_svc)
        self.assertIn("SystemdService=helysium-sleep-config.service", dbus_svc)

        # 4. E3: tmpfiles.d rule and hardened systemd unit without RuntimeDirectory hack or '-' prefix
        tmpfiles = (PACKAGING_DIR / "helysium-sleep-config.tmpfiles").read_text(encoding="utf-8").strip()
        self.assertEqual(tmpfiles, "d /run/systemd/sleep.conf.d 0755 root root -")

        unit = (PACKAGING_DIR / "helysium-sleep-config.service").read_text(encoding="utf-8")
        for directive in (
            "Type=dbus",
            "BusName=org.helysium.SleepConfig",
            "ExecStart=/usr/lib/helysium/helysium-sleep-config",
            "ProtectSystem=strict",
            "ReadWritePaths=/run/systemd/sleep.conf.d",
            "ProtectHome=yes",
            "PrivateTmp=yes",
            "PrivateNetwork=yes",
            "NoNewPrivileges=yes",
            "MemoryDenyWriteExecute=yes",
            "CapabilityBoundingSet=",
        ):
            self.assertIn(directive, unit)
        self.assertNotIn("ReadWritePaths=-/", unit)
        self.assertNotIn("RuntimeDirectory=", unit)
        self.assertNotIn("RuntimeDirectoryPreserve=", unit)

        # 5. PKGBUILD installs all 5 system files (including tmpfiles.d)
        pkgbuild = (PACKAGING_DIR / "PKGBUILD").read_text(encoding="utf-8")
        for dest in (
            "/usr/share/dbus-1/system-services/org.helysium.SleepConfig.service",
            "/usr/share/dbus-1/system.d/org.helysium.SleepConfig.conf",
            "/usr/lib/systemd/system/helysium-sleep-config.service",
            "/usr/lib/tmpfiles.d/helysium-sleep-config.conf",
            "/usr/share/polkit-1/actions/org.helysium.shell.sleep-delay.policy",
        ):
            self.assertIn(dest, pkgbuild)

    def test_dbus_registration_order_fail_closed_and_shell_guard_contracts(self) -> None:
        # E1 & E2 in main.cpp
        main_cpp = (EXTRAS_SLEEP_DIR / "main.cpp").read_text(encoding="utf-8")
        self.assertIn("message().service()", main_cpp)
        self.assertIn('u"system-bus-name"_s', main_cpp)
        self.assertIn("quint32(0)", main_cpp)
        self.assertIn("SuspendThenHibernateWithFlags", main_cpp)
        # E1: fail-closed nullopt on ListSessions failure
        self.assertIn("std::optional<int> countDistinctActiveSessionUids()", main_cpp)
        self.assertIn("return std::nullopt;", main_cpp)
        # E2: registerObject strictly before registerService, with unregisterObject on failure
        obj_pos = main_cpp.index("bus.registerObject(kObjectPath")
        svc_pos = main_cpp.index("bus.registerService(kBusName)")
        self.assertLess(obj_pos, svc_pos)
        self.assertIn("bus.unregisterObject(kObjectPath);", main_cpp)

        # M3 in SessionManager: guard timer, sequence counter, m_inSleepCycle protection
        sm_hpp = (REPO_ROOT / "plugin" / "src" / "HelysIum" / "Services" / "sessionmanager.hpp").read_text(
            encoding="utf-8"
        )
        sm_cpp = (REPO_ROOT / "plugin" / "src" / "HelysIum" / "Services" / "sessionmanager.cpp").read_text(
            encoding="utf-8"
        )
        self.assertIn("QTimer m_sleepPendingGuard;", sm_hpp)
        self.assertIn("quint64 m_sleepRequestSeq", sm_hpp)
        self.assertIn("bool m_inSleepCycle", sm_hpp)
        self.assertIn("handleSleepPendingTimeout()", sm_hpp)
        self.assertIn("if (!m_inSleepCycle)", sm_cpp)
        self.assertIn("if (reqSeq == m_sleepRequestSeq && reply.isError() && !m_inSleepCycle)", sm_cpp)
        self.assertIn("m_sleepPendingGuard.start(kSleepPendingGuardMs);", sm_cpp)
        self.assertIn("m_sleepPendingGuard.stop();", sm_cpp)
        self.assertNotIn("pkexec", sm_cpp)
        self.assertNotIn("QProcess", sm_cpp)

        # Shell config and QML wiring
        session_cfg = (REPO_ROOT / "plugin" / "src" / "HelysIum" / "Config" / "sessionconfig.hpp").read_text(
            encoding="utf-8"
        )
        self.assertIn("CONFIG_PROPERTY(int, suspendHibernateDelayMinutes, 15)", session_cfg)
        session_qml = (REPO_ROOT / "modules" / "session" / "Content.qml").read_text(encoding="utf-8")
        self.assertIn("SessionManager.suspendWithConfiguredDelay(Config.session.suspendHibernateDelayMinutes)", session_qml)
        self.assertIn("disabled: SessionManager.sleepPending", session_qml)
        services_qml = (REPO_ROOT / "modules" / "nexus" / "pages" / "ServicesPage.qml").read_text(encoding="utf-8")
        self.assertIn('Tr.tr("Power & sleep")', services_qml)
        self.assertIn("sleepDelayPresets: [0, 5, 10, 15, 20, 30, 45, 60]", services_qml)
        self.assertIn("SessionManager.detectAdminSleepOverride()", services_qml)

    def test_shell_version_is_0_1_7(self) -> None:
        version = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "0.1.7")
        pkgbuild = (PACKAGING_DIR / "PKGBUILD").read_text(encoding="utf-8")
        self.assertRegex(pkgbuild, re.compile(r"^pkgver=0\.1\.7$", re.M))
        self.assertRegex(pkgbuild, re.compile(r"^pkgrel=1$", re.M))


if __name__ == "__main__":
    unittest.main()
