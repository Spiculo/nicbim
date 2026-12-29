// SPDX-License-Identifier: GPL-3.0-or-later
// D102 phase 2: the app hosts a live agent session; the CLI finds it, a task becomes a proposal, and the
// Review / Accept path combines it into the base option.
#include <QAction>
#include <QApplication>
#include <QComboBox>
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QPlainTextEdit>
#include <QProcess>
#include <QProcessEnvironment>
#include <QPushButton>
#include <QSignalSpy>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTableWidget>
#include <QTextBrowser>
#include <QThread>
#include <QTimer>
#include <QTreeWidget>
#include <QtTest>

#include <DockManager.h>
#include <DockWidget.h>

#include "AssistantPanel.h"
#include "StudioPanel.h"
#include "MainWindow.h"
#include "ProposalBar.h"
#include <Graphic3d_Camera.hxx>
#include <V3d_View.hxx>
#include <cmath>
#include "ProposalDialog.h"
#include "PythonEngine.h"
#include "Viewport.h"

namespace {

QString pythonExe()
{
    const QString prefix = qEnvironmentVariable("CONDA_PREFIX");
    if (!prefix.isEmpty()) {
        const QString exe = prefix + QStringLiteral("/python.exe");
        if (QFileInfo::exists(exe))
            return exe;
        const QString bin = prefix + QStringLiteral("/bin/python");
        if (QFileInfo::exists(bin))
            return bin;
    }
    return QStandardPaths::findExecutable(QStringLiteral("python"));
}

QJsonObject runKimbim(const QString& project, const QStringList& args)
{
    QProcess process;
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(QStringLiteral("PYTHONPATH"), qEnvironmentVariable("KIMBIM_PYTHON_PATH"));
    // qputenv in initTestCase must reach the child: systemEnvironment() is not guaranteed to see it.
    const QByteArray dataDir = qgetenv("KIMBIM_DATA_DIR");
    if (!dataDir.isEmpty())
        env.insert(QStringLiteral("KIMBIM_DATA_DIR"), QString::fromUtf8(dataDir));
    process.setProcessEnvironment(env);
    process.setProgram(pythonExe());
    QStringList all{QStringLiteral("-m"), QStringLiteral("kimbim"), QStringLiteral("--project"), project};
    all += args;
    all << QStringLiteral("--json");
    process.setArguments(all);
    process.start();
    QElapsedTimer timer;
    timer.start();
    while (process.state() != QProcess::NotRunning && timer.elapsed() < 120000) {
        QCoreApplication::processEvents(); // the live server needs its poll timer while the CLI waits
        QThread::msleep(10);
    }
    if (process.state() != QProcess::NotRunning) {
        process.kill();
        return {};
    }
    const QJsonDocument doc = QJsonDocument::fromJson(process.readAllStandardOutput().trimmed());
    return doc.object();
}

} // namespace

class TestAgentLive : public QObject {
    Q_OBJECT
private slots:
    void initTestCase()
    {
        QStandardPaths::setTestModeEnabled(true);
        QVERIFY(m_tmp.isValid());
        qputenv("KIMBIM_DATA_DIR", m_tmp.filePath(QStringLiteral("data")).toUtf8());
        // D423: studio agents in this test replay a script instead of calling a model (set before Python starts:
        // the runner process inherits the embedded interpreter's environment)
        const QString script = m_tmp.filePath(QStringLiteral("studio-script.json"));
        QFile file(script);
        QVERIFY(file.open(QIODevice::WriteOnly));
        file.write(R"([{"text": "Adding a garden wall", "calls": [{"name": "create_wall", "args": {"level": "Level 1",
            "start": [20, 0], "end": [24, 0], "height": 1.5}}]}, {"text": "Done: one garden wall."}])");
        file.close();
        qputenv("KIMBIM_STUDIO_PROVIDER", "scripted");
        qputenv("KIMBIM_STUDIO_SCRIPT", script.toUtf8());
        QString error;
        QVERIFY2(kimbim::PythonEngine::instance().start(&error), qPrintable(error));
        m_ifc = m_tmp.filePath(QStringLiteral("house.ifc"));
        m_nic = m_tmp.filePath(QStringLiteral("house.nic"));
        QVERIFY(kimbim::PythonEngine::instance().callJson("_write_sample_house", {m_ifc}, &error)
                    .object().value("ok").toBool());
        const QJsonObject imported = kimbim::PythonEngine::instance().callJson("import_ifc", {m_ifc, m_nic}, &error)
                                         .object();
        QVERIFY2(imported.value("ok").toBool(), qPrintable(imported.value("error").toString() + error));
        kimbim::PythonEngine::instance().callJson("close_document", {});
    }

    // D390: an agent reads and changes shortcuts and preferences; each change waits for the user's answer.
    void agentChangesShortcutsAndPreferencesOnlyWithConsent()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1280, 800);
        w.show();
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.openPath(m_nic));
        QVERIFY(loaded.wait(120000));
        QTRY_VERIFY_WITH_TIMEOUT(w.findChild<QLabel*>(QStringLiteral("agentStatus"))->isVisible(), 30000);
        QAction* wall = w.findChild<QAction*>(QStringLiteral("actionWallTool"));
        QVERIFY(wall);
        const QList<QKeySequence> before = wall->shortcuts();
        const auto app = [&](const char* tool, const char* option, const QString& value) {
            QStringList args{QStringLiteral("app"), QLatin1String(tool)};
            if (option)
                args << QLatin1String(option) << value;
            return runKimbim(m_nic, args);
        };

        const QJsonObject listed = app("shortcuts", "--search", QStringLiteral("actionWallTool"));
        QVERIFY2(listed.value("ok").toBool(), qPrintable(QJsonDocument(listed).toJson()));
        QCOMPARE(listed.value("result").toObject().value("shortcuts").toArray().size(), 1);

        const QString change = QStringLiteral("[{\"command\":\"actionWallTool\",\"keys\":\"Ctrl+Alt+Shift+W\"}]");
        int asked = 0;
        QStringList lines;
        bool allow = false;
        w.setAgentConfirm([&](const QString&, const QStringList& l) {
            ++asked;
            lines = l;
            return allow;
        });
        QJsonObject r = app("set-shortcuts", "--changes", change);
        QVERIFY(!r.value("ok").toBool());
        QCOMPARE(r.value("error").toObject().value("code").toString(), QStringLiteral("declined"));
        QCOMPARE(asked, 1);
        QCOMPARE(wall->shortcuts(), before);

        allow = true;
        r = app("set-shortcuts", "--changes", change);
        QVERIFY2(r.value("ok").toBool(), qPrintable(QJsonDocument(r).toJson()));
        QCOMPARE(asked, 2);
        QCOMPARE(wall->shortcut(), QKeySequence(QStringLiteral("Ctrl+Alt+Shift+W"), QKeySequence::PortableText));
        r = app("set-shortcuts", "--changes", QStringLiteral("[{\"command\":\"actionWallTool\",\"keys\":\"default\"}]"));
        QVERIFY(r.value("ok").toBool());
        QCOMPARE(wall->shortcuts(), before);

        // A wrong value never reaches the user; a right one shows the old and new values.
        asked = 0;
        r = app("set-preferences", "--changes", QStringLiteral("{\"theme\":\"pink\"}"));
        QCOMPARE(r.value("error").toObject().value("code").toString(), QStringLiteral("bad_input"));
        QCOMPARE(asked, 0);
        const double fov = w.preferences().value(QStringLiteral("field_of_view")).toDouble();
        r = app("set-preferences", "--changes", QStringLiteral("{\"field_of_view\":%1}").arg(fov + 5));
        QVERIFY2(r.value("ok").toBool(), qPrintable(QJsonDocument(r).toJson()));
        QCOMPARE(asked, 1);
        QVERIFY(lines.value(0).contains(QStringLiteral("field_of_view")));
        QCOMPARE(w.preferences().value(QStringLiteral("field_of_view")).toDouble(), fov + 5);
        w.preferences().setValue(QStringLiteral("field_of_view"), fov);
        w.preferences().save();
        w.close();
    }

    void cliTaskBecomesAProposalAndIsAccepted()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1280, 800);
        w.show();
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.openPath(m_nic));
        QVERIFY(loaded.wait(120000));
        QTRY_VERIFY_WITH_TIMEOUT(w.findChild<QLabel*>(QStringLiteral("agentStatus"))->isVisible(), 30000);
        auto* assistantDock = w.dockLayout()->manager()->findDockWidget(QStringLiteral("assistant"));
        QVERIFY(assistantDock);
        QVERIFY(assistantDock->widget());

        QString wall;
        for (const QString& guid : w.viewport()->guids()) {
            const QJsonObject p = kimbim::PythonEngine::instance().callJson("properties", {guid}).object();
            if (p.value("type").toString() == QLatin1String("IfcWall")) {
                wall = guid;
                break;
            }
        }
        QVERIFY(!wall.isEmpty());

        const QJsonObject started = runKimbim(m_nic, {QStringLiteral("task"), QStringLiteral("start"),
                                                      QStringLiteral("--title"), QStringLiteral("Live walls")});
        QVERIFY2(started.value("ok").toBool(), qPrintable(QJsonDocument(started).toJson()));
        const QString task = started.value("result").toObject().value("id").toString();
        QVERIFY(!task.isEmpty());

        const QJsonObject renamed = runKimbim(m_nic, {QStringLiteral("elements"), QStringLiteral("rename"),
                                                      QStringLiteral("--elements"), QStringLiteral("{\"kind\":\"wall\"}"),
                                                      QStringLiteral("--name"), QStringLiteral("Live wall"),
                                                      QStringLiteral("--task"), task});
        QVERIFY2(renamed.value("ok").toBool(), qPrintable(QJsonDocument(renamed).toJson()));

        const QJsonObject finished = runKimbim(m_nic, {QStringLiteral("task"), QStringLiteral("finish"),
                                                       QStringLiteral("--summary"), QStringLiteral("renamed"),
                                                       QStringLiteral("--task"), task});
        QVERIFY2(finished.value("ok").toBool(), qPrintable(QJsonDocument(finished).toJson()));

        kimbim::ProposalBar* bar = w.findChild<kimbim::ProposalBar*>();
        QVERIFY(bar);
        // isVisible() on a widget inside a tool bar's QWidgetAction said true while the widget stayed
        // hidden (the owner saw no bar at all); the hidden flag is the one that decides painting.
        QTRY_VERIFY_WITH_TIMEOUT(bar->isVisible() && !bar->isHidden(), 30000);
        // The owner can hide a proposal that is not being reviewed; the bar comes back on request and
        // by itself when the set of proposals changes (tested through the findable hide button).
        QPushButton* hide = w.findChild<QPushButton*>(QStringLiteral("proposalHide"));
        QVERIFY(hide);
        hide->click();
        QTRY_VERIFY_WITH_TIMEOUT(bar->isHidden(), 30000);
        bar->showAgain();
        QTRY_VERIFY_WITH_TIMEOUT(!bar->isHidden(), 30000);
        QPushButton* review = w.findChild<QPushButton*>(QStringLiteral("proposalReview"));
        QVERIFY(review);
        bool sawDialog = false, sawChanges = false, accepted = false;
        QTimer::singleShot(250, &w, [&] {
            auto* dialog = qobject_cast<kimbim::ProposalDialog*>(QApplication::activeModalWidget());
            if (!dialog)
                return;
            sawDialog = true;
            sawChanges = dialog->changeTree()->topLevelItemCount() > 0;
            auto* accept = dialog->acceptButton();
            if (accept && accept->isEnabled()) {
                accepted = true;
                accept->click(); // Review opens the IDE-like diff/merge window
            } else {
                dialog->reject(); // never leave the test hanging in a modal loop
            }
        });
        QSignalSpy reloaded(&w, &kimbim::MainWindow::loadFinished);
        review->click();
        QVERIFY(reloaded.wait(120000));
        QVERIFY(sawDialog);
        QVERIFY(sawChanges);
        QVERIFY(accepted);
        QTRY_VERIFY_WITH_TIMEOUT(!bar->isVisible(), 30000);
        QTRY_VERIFY_WITH_TIMEOUT(kimbim::PythonEngine::instance().callJson("agent_proposals", {})
                        .object().value("proposals").toArray().isEmpty(), 30000);
        QTRY_VERIFY_WITH_TIMEOUT(kimbim::PythonEngine::instance().callJson("properties", {wall})
                        .object().value("name").toString() == QLatin1String("Live wall"), 30000);
    }

    void studioPanelShowsAStudioAgentAndItsFeed()
    {
        // D423: the Studio panel starts an agent on the open project and shows its feed. The test has no
        // provider key, so the runner fails at once with a message the architect can read.
        const QString nic = m_tmp.filePath(QStringLiteral("studio.nic"));
        QString error;
        const QJsonObject imported = kimbim::PythonEngine::instance().callJson("import_ifc", {m_ifc, nic}, &error)
                                         .object();
        QVERIFY2(imported.value("ok").toBool(), qPrintable(imported.value("error").toString() + error));
        kimbim::PythonEngine::instance().callJson("close_document", {});
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1280, 800);
        w.show();
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.openPath(nic));
        QVERIFY(loaded.wait(120000));
        auto* dock = w.dockLayout()->manager()->findDockWidget(QStringLiteral("studio"));
        QVERIFY(dock);
        auto* panel = qobject_cast<kimbim::StudioPanel*>(dock->widget());
        QVERIFY(panel);
        qInfo("studio: loaded");
        const int before = w.viewport()->guids().size();
        // as the architect does: the brief in the box, then Start
        panel->findChild<QPlainTextEdit*>(QStringLiteral("studioInput"))->setPlainText(QStringLiteral("Design a small shed"));
        panel->findChild<QPushButton*>(QStringLiteral("studioStart"))->click();
        const QString id = panel->sessionId();
        QVERIFY2(!id.isEmpty(), qPrintable(panel->findChild<QLabel*>(QStringLiteral("studioState"))->text()));
        auto* feed = panel->findChild<QTextBrowser*>(QStringLiteral("studioFeed"));
        auto* state = panel->findChild<QLabel*>(QStringLiteral("studioState"));
        // the agent runs in its own process; its wall reaches this window through the live session
        QTRY_VERIFY_WITH_TIMEOUT(w.viewport()->guids().size() > before, 120000);
        QTRY_VERIFY_WITH_TIMEOUT(feed->toPlainText().contains(QStringLiteral("Done: one garden wall.")), 60000);
        QVERIFY(feed->toPlainText().contains(QStringLiteral("Design a small shed")));
        QTRY_VERIFY_WITH_TIMEOUT(state->text().contains(QStringLiteral("Waiting")), 30000);
        const QJsonObject said = kimbim::PythonEngine::instance().callJson(
            "studio_send", {id, QStringLiteral("say"), QStringLiteral("Make it 3 by 4 metres")}).object();
        QVERIFY(said.value("ok").toBool());
        QTRY_VERIFY_WITH_TIMEOUT(feed->toPlainText().contains(QStringLiteral("Make it 3 by 4 metres")), 15000);
        kimbim::PythonEngine::instance().callJson("studio_send", {id, QStringLiteral("stop"), QString()});
        QTRY_VERIFY_WITH_TIMEOUT(state->text().contains(QStringLiteral("Stopped")), 30000);
    }

    void viewToolsChangeTheWindowNotTheModel()
    {
        // D240: view.isolate / view.show_all from the CLI reach the live app's viewport after the call.
        // Its own project: the test before leaves an accepted proposal (and its window's state) in m_nic.
        const QString nic = m_tmp.filePath(QStringLiteral("view.nic"));
        QString error;
        const QJsonObject imported = kimbim::PythonEngine::instance().callJson("import_ifc", {m_ifc, nic}, &error)
                                         .object();
        QVERIFY2(imported.value("ok").toBool(), qPrintable(imported.value("error").toString() + error));
        kimbim::PythonEngine::instance().callJson("close_document", {});
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1280, 800);
        w.show();
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.openPath(nic));
        QVERIFY(loaded.wait(120000));
        QTRY_VERIFY_WITH_TIMEOUT(w.findChild<QLabel*>(QStringLiteral("agentStatus"))->isVisible(), 30000);
        const int all = w.viewport()->visibleElementCount();
        QVERIFY(all > 8);

        const QJsonObject isolated = runKimbim(nic, {QStringLiteral("view"), QStringLiteral("isolate"),
                                                       QStringLiteral("--elements"), QStringLiteral("{\"kind\":\"wall\"}")});
        QVERIFY2(isolated.value("ok").toBool(), qPrintable(QJsonDocument(isolated).toJson()));
        QTRY_COMPARE_WITH_TIMEOUT(w.viewport()->visibleElementCount(), 8, 30000); // the house's 8 walls
        const QJsonObject afterIsolate = kimbim::PythonEngine::instance().callJson("state", {}).object();
        QVERIFY(!afterIsolate.value("dirty").toBool()); // display only: the model and its history are unchanged

        const QJsonObject shown = runKimbim(nic, {QStringLiteral("view"), QStringLiteral("show-all")});
        QVERIFY2(shown.value("ok").toBool(), qPrintable(QJsonDocument(shown).toJson()));
        QTRY_COMPARE_WITH_TIMEOUT(w.viewport()->visibleElementCount(), all, 30000);

        // D250: view modes, the camera, trace reference and the section box, all display only.
        QAction* white = w.findChild<QAction*>(QStringLiteral("actionWhiteModel"));
        QAction* box = w.findChild<QAction*>(QStringLiteral("actionSectionBox"));
        QVERIFY(white && box && !white->isChecked() && !box->isChecked());
        QVERIFY(runKimbim(nic, {QStringLiteral("view"), QStringLiteral("style"), QStringLiteral("--white-model")})
                    .value("ok").toBool());
        QTRY_VERIFY_WITH_TIMEOUT(white->isChecked() && w.viewport()->whiteModel(), 30000);
        QVERIFY(runKimbim(nic, {QStringLiteral("view"), QStringLiteral("camera"), QStringLiteral("--eye"),
                                   QStringLiteral("[3,-12,1.7]"), QStringLiteral("--target"), QStringLiteral("[3,0,1.5]")})
                    .value("ok").toBool());
        QTRY_VERIFY_WITH_TIMEOUT(std::abs(w.viewport()->view()->Camera()->Eye().Y() + 12.0) < 1e-6, 30000);
        QVERIFY(w.viewport()->isPerspective());
        QVERIFY(runKimbim(nic, {QStringLiteral("view"), QStringLiteral("section-box"), QStringLiteral("--box"),
                                   QStringLiteral("{\"min\":[0,0,0],\"max\":[5,4,3]}")})
                    .value("ok").toBool());
        QTRY_VERIFY_WITH_TIMEOUT(box->isChecked(), 30000);
        QVERIFY(runKimbim(nic, {QStringLiteral("view"), QStringLiteral("section-box"), QStringLiteral("--off")})
                    .value("ok").toBool());
        QTRY_VERIFY_WITH_TIMEOUT(!box->isChecked(), 30000);
        QVERIFY(runKimbim(nic, {QStringLiteral("view"), QStringLiteral("trace"), QStringLiteral("--mode"),
                                   QStringLiteral("below")})
                    .value("ok").toBool());
        QTRY_COMPARE_WITH_TIMEOUT(w.traceMode(), QStringLiteral("below"), 30000);
        QVERIFY(!kimbim::PythonEngine::instance().callJson("state", {}).object().value("dirty").toBool());
    }

    void proposalDialogShowsTheDiffAndResolvesConflicts()
    {
        const QJsonObject proposal{{QStringLiteral("title"), QStringLiteral("Widen windows")},
            {QStringLiteral("client"), QStringLiteral("Assistant")},
            {QStringLiteral("summary"), QStringLiteral("Widened the first floor windows.")},
            {QStringLiteral("option"), QStringLiteral("agent/widen")},
            {QStringLiteral("base_option"), QStringLiteral("main")},
            {QStringLiteral("base_version"), QStringLiteral("abc123")},
            {QStringLiteral("counts"), QJsonObject{{QStringLiteral("modified"), 1}}}};
        const auto bridge = [](const char* fn, const QStringList& args) -> QJsonObject {
            const QString name = QLatin1String(fn);
            if (name == QLatin1String("compare"))
                return {{QStringLiteral("ok"), true},
                    {QStringLiteral("added"), QJsonArray{}},
                    {QStringLiteral("modified"), QJsonArray{QJsonObject{{QStringLiteral("guid"), QStringLiteral("g1")},
                                                          {QStringLiteral("name"), QStringLiteral("Window")},
                                                          {QStringLiteral("type"), QStringLiteral("IfcWindow")}}}},
                    {QStringLiteral("removed"), QJsonArray{}}};
            if (name == QLatin1String("before_after"))
                return {{QStringLiteral("ok"), true}, {QStringLiteral("before_exists"), true},
                    {QStringLiteral("after_exists"), true},
                    {QStringLiteral("rows"), QJsonArray{QJsonObject{{QStringLiteral("field"), QStringLiteral("Width")},
                                                          {QStringLiteral("before"), QStringLiteral("1.2")},
                                                          {QStringLiteral("after"), QStringLiteral("1.7")},
                                                          {QStringLiteral("changed"), true}}}}};
            if (name == QLatin1String("combine_preview")) {
                const QJsonObject resolutions = QJsonDocument::fromJson(args.value(1).toUtf8()).object();
                const bool resolved = resolutions.contains(QStringLiteral("c1"));
                return {{QStringLiteral("ok"), true}, {QStringLiteral("status"), QStringLiteral("merge")},
                    {QStringLiteral("from_theirs"), QJsonArray{QStringLiteral("g1")}},
                    {QStringLiteral("conflicts"),
                        QJsonArray{QJsonObject{{QStringLiteral("id"), QStringLiteral("c1")},
                            {QStringLiteral("kind"), QStringLiteral("attribute")},
                            {QStringLiteral("ifc_type"), QStringLiteral("IfcWindow")},
                            {QStringLiteral("name"), QStringLiteral("Window")},
                            {QStringLiteral("attribute"), QStringLiteral("Width")},
                            {QStringLiteral("base_text"), QStringLiteral("1.2")},
                            {QStringLiteral("ours_text"), QStringLiteral("1.3")},
                            {QStringLiteral("theirs_text"), QStringLiteral("1.7")},
                            {QStringLiteral("options"), QJsonArray{QStringLiteral("ours"), QStringLiteral("theirs")}}}}},
                    {QStringLiteral("unresolved"), resolved ? QJsonArray{} : QJsonArray{QStringLiteral("c1")}}};
            }
            return {{QStringLiteral("ok"), false}, {QStringLiteral("error"), QStringLiteral("unexpected call")}};
        };
        kimbim::ProposalDialog dialog(bridge, proposal);
        QCOMPARE(dialog.changeTree()->topLevelItemCount(), 3);
        QTreeWidgetItem* modified = dialog.changeTree()->topLevelItem(1);
        QVERIFY(modified && modified->childCount() == 1);
        dialog.changeTree()->setCurrentItem(modified->child(0));
        QCOMPARE(dialog.findChild<QTableWidget*>(QStringLiteral("proposalDetails"))->rowCount(), 1);
        QCOMPARE(dialog.conflictTable()->rowCount(), 1);
        QVERIFY(!dialog.acceptButton()->isEnabled()); // c1 has no choice yet
        auto* box = qobject_cast<QComboBox*>(dialog.conflictTable()->cellWidget(0, 5));
        QVERIFY(box);
        box->setCurrentIndex(box->findData(QStringLiteral("theirs")));
        QCoreApplication::processEvents(); // the dialog refreshes the conflicts after a choice
        QVERIFY(dialog.acceptButton()->isEnabled());
        QCOMPARE(dialog.resolutions().value(QStringLiteral("c1")).toString(), QStringLiteral("theirs"));
    }

private:
    QTemporaryDir m_tmp;
    QString m_ifc, m_nic;
};

QTEST_MAIN(TestAgentLive)
#include "test_agent_live.moc"
