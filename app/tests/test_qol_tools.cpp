// SPDX-License-Identifier: GPL-3.0-or-later
// QolTools.cpp: the view's right-click menu, command search, Repeat last command, the Undo history
// panel, nudging, the object-snap and ortho toggles, dropped files and printing sheets.
#include <QAction>
#include <QDir>
#include <QFile>
#include <QGraphicsEllipseItem>
#include <QGraphicsScene>
#include <QGraphicsView>
#include <QJsonArray>
#include <QJsonObject>
#include <QLineEdit>
#include <QListWidget>
#include <QMenu>
#include <QMenuBar>
#include <QPrinter>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QToolButton>
#include <QtTest>

#include "LevelsBar.h"
#include "MainWindow.h"
#include "ToolPalette.h"
#include "PythonEngine.h"
#include "NodeGraph.h"
#include "QolTools.h"
#include "SheetExport.h"
#include "Snapper.h"
#include "Units.h"
#include "Viewport.h"
#include "WallTool.h"

namespace {

QAction* action(kimbim::MainWindow& w, const char* name)
{
    QAction* a = w.findChild<QAction*>(QString::fromLatin1(name));
    if (!a)
        qFatal("missing action %s", name);
    return a;
}

QString drawWall(kimbim::MainWindow& w, QPointF a = QPointF(0, 0), QPointF b = QPointF(4, 0))
{
    const QStringList before = w.viewport()->guids();
    w.setTool(kimbim::MainWindow::Tool::Wall);
    w.wallTool()->setTolerance(0.05);
    w.wallTool()->click(a);
    w.wallTool()->click(b);
    w.setTool(kimbim::MainWindow::Tool::None);
    for (const QString& g : w.viewport()->guids())
        if (!before.contains(g))
            return g;
    return {};
}

QStringList rows(QListWidget* list)
{
    QStringList out;
    for (int i = 0; i < list->count(); ++i)
        out << list->item(i)->text();
    return out;
}

QStringList actionNames(QMenu* menu)
{
    QStringList out;
    for (QAction* a : menu->actions())
        if (!a->isSeparator())
            out << a->objectName();
    return out;
}

} // namespace

class TestQolTools : public QObject {
    Q_OBJECT
private slots:
    void initTestCase() { QStandardPaths::setTestModeEnabled(true); }

    void commandSearchFindsMenuCommandsByWords()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        const QList<kimbim::CommandEntry> all = kimbim::collectCommands(&w);
        QVERIFY(all.size() > 100);
        auto has = [&](const QList<kimbim::CommandEntry>& list, const char* name) {
            for (const auto& e : list)
                if (e.action->objectName() == QLatin1String(name))
                    return true;
            return false;
        };
        QVERIFY(has(all, "actionMassingBox"));
        const auto massing = kimbim::filterCommands(all, QStringLiteral("massing"));
        QVERIFY(!massing.isEmpty());
        QCOMPARE(massing.first().action->objectName(), QStringLiteral("actionMassingBox"));
        // every word must match; the menu path counts ("model" is the Massing box's menu)
        QVERIFY(has(kimbim::filterCommands(all, QStringLiteral("box model")), "actionMassingBox"));
        QVERIFY(kimbim::filterCommands(all, QStringLiteral("massing zzzz")).isEmpty());
        // accents and case are ignored
        QVERIFY(has(kimbim::filterCommands(all, QStringLiteral("MÁSSING")), "actionMassingBox"));
        QCOMPARE(kimbim::filterCommands(all, QString()).size(), all.size());

        kimbim::CommandSearchDialog dialog(&w);
        dialog.search()->setText(QStringLiteral("fit all"));
        QVERIFY(dialog.list()->count() >= 1);
        QTest::keyClick(dialog.search(), Qt::Key_Return);
        QVERIFY(dialog.chosen());
        QCOMPARE(kimbim::commandText(dialog.chosen()), QStringLiteral("Fit all"));
        QCOMPARE(dialog.result(), int(QDialog::Accepted));
        QVERIFY(action(w, "actionSearchCommands")->shortcuts().contains(QKeySequence(Qt::CTRL | Qt::Key_K)));
    }

    void modelMenuIsGroupedIntoSubmenus()
    {
        kimbim::MainWindow w(nullptr, true);
        for (const char* name : {"modelMenuElements", "modelMenuMassing", "modelMenuSite", "modelMenuAnnotation",
                 "modelMenuTypes", "modelMenuLinks", "modelMenuAnalysis"})
            QVERIFY2(w.findChild<QMenu*>(QLatin1String(name)), name);
        auto* massing = w.findChild<QMenu*>(QStringLiteral("modelMenuMassing"));
        QVERIFY(massing->actions().contains(action(w, "actionPushPull")));
        auto* analysis = w.findChild<QMenu*>(QStringLiteral("modelMenuAnalysis"));
        QVERIFY(analysis->actions().contains(action(w, "actionEnergyReport")));
        // still found by the command search, with the submenu in its path
        for (const auto& e : kimbim::collectCommands(&w))
            if (e.action == action(w, "actionPushPull"))
                QVERIFY(e.path.contains(kimbim::commandText(massing->menuAction())));
    }

    void rightClickMenuOffersCommandsForTheSelection()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        std::unique_ptr<QMenu> empty(w.buildViewContextMenu());
        QVERIFY(actionNames(empty.get()).contains(QStringLiteral("actionShowAll")));
        QVERIFY(!actionNames(empty.get()).contains(QStringLiteral("actionDelete")));
        const QString wall = drawWall(w);
        QVERIFY(!wall.isEmpty());
        w.viewport()->selectGuids({wall});
        w.setSelection({wall});
        std::unique_ptr<QMenu> menu(w.buildViewContextMenu());
        const QStringList names = actionNames(menu.get());
        for (const char* name : {"actionShowProperties", "actionMoveTool", "actionRotateTool", "actionMirror",
                 "actionHideSelected", "actionGroup", "actionLock", "actionDelete", "actionSearchCommands"})
            QVERIFY2(names.contains(QLatin1String(name)), name);
        // the menu's Delete is the Edit menu's own command
        QCOMPARE(menu->actions().last()->objectName(), QStringLiteral("actionSearchCommands"));
        // a right click on an element that is not selected selects it first
        const QString other = drawWall(w, QPointF(0, 3), QPointF(4, 3));
        QSignalSpy spy(w.viewport(), &kimbim::Viewport::contextMenuRequested);
        emit w.viewport()->contextMenuRequested(QPoint(10, 10), other);
        QCOMPARE(w.selection(), QStringList{other});
        for (QMenu* open : w.findChildren<QMenu*>(QStringLiteral("viewContextMenu")))
            open->close();
    }

    void undoHistoryNamesStepsAndJumps()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        kimbim::UndoHistoryPanel* panel = w.undoHistoryPanel();
        QVERIFY(panel);
        QCOMPARE(panel->list()->count(), 1); // "As opened"
        drawWall(w);
        drawWall(w, QPointF(0, 3), QPointF(4, 3));
        QStringList labels = rows(panel->list());
        QCOMPARE(labels.size(), 3);
        QCOMPARE(labels.at(1), QStringLiteral("Wall")); // drawn with the Wall tool
        QCOMPARE(panel->current(), 2);
        const int walls = w.viewport()->guids().size();
        w.jumpInHistory(-2); // the "As opened" row
        QCOMPARE(panel->current(), 0);
        QCOMPARE(w.viewport()->guids().size(), walls - 2);
        QCOMPARE(panel->list()->count(), 3); // the undone steps stay listed, greyed
        emit panel->jumpRequested(1);
        QCOMPARE(panel->current(), 1);
        QCOMPARE(w.viewport()->guids().size(), walls - 1);
        // a command started by the user names its step
        const QString wall = w.viewport()->guids().last();
        w.viewport()->selectGuids({wall});
        w.setSelection({wall});
        w.runCommand(action(w, "actionLock"));
        labels = rows(panel->list());
        QCOMPARE(labels.size(), 3); // the redo step was replaced by the new one
        QCOMPARE(labels.last(), kimbim::commandText(action(w, "actionLock")).remove(QStringLiteral("...")).trimmed());
    }

    void repeatLastCommandRunsItAgain()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QAction* repeat = action(w, "actionRepeatLast");
        QVERIFY(!repeat->isEnabled());
        QAction* hide = action(w, "actionHideSelected");
        int runs = 0;
        connect(hide, &QAction::triggered, &w, [&runs] { ++runs; });
        w.runCommand(hide);
        QCOMPARE(runs, 1);
        QVERIFY(repeat->isEnabled());
        QCOMPARE(w.lastCommand(), hide);
        repeat->trigger();
        QCOMPARE(runs, 2);
        w.runCommand(action(w, "actionUndo")); // undo is never what Repeat repeats
        QCOMPARE(w.lastCommand(), hide);
        std::unique_ptr<QMenu> menu(w.buildViewContextMenu());
        QCOMPARE(menu->actions().first(), repeat);
    }

    void arrowKeysNudgeTheSelection()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        const QString wall = drawWall(w);
        w.nudgeSelection(1, 0, false); // nothing selected: nothing happens
        QCOMPARE(w.undoHistoryPanel()->current(), 1);
        w.viewport()->selectGuids({wall});
        w.setSelection({wall});
        QSignalSpy spy(w.viewport(), &kimbim::Viewport::nudgeRequested);
        QTest::keyClick(w.viewport(), Qt::Key_Right, Qt::ShiftModifier);
        QCOMPARE(spy.count(), 1);
        QCOMPARE(spy.first().at(0).toInt(), 1);
        QCOMPARE(spy.first().at(2).toBool(), true);
        QCOMPARE(w.undoHistoryPanel()->current(), 2);
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(), QStringLiteral("Nudge"));
    }

    void snapAndOrthoToggles()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QAction* snaps = action(w, "actionObjectSnaps");
        QAction* ortho = action(w, "actionOrthoLock");
        QCOMPARE(snaps->shortcut(), QKeySequence(Qt::Key_F3));
        QCOMPARE(ortho->shortcut(), QKeySequence(Qt::Key_F8));
        QVERIFY(snaps->isChecked());
        kimbim::Snapper snapper;
        snapper.setWalls({kimbim::SnapWall{QStringLiteral("w"), QPointF(0, 0), QPointF(4, 0)}});
        QCOMPARE(snapper.snap(QPointF(0.03, 0.02), 0.1).kind, kimbim::Snap::Endpoint);
        snaps->setChecked(false);
        QVERIFY(!kimbim::Snapper::objectSnapsEnabled());
        QVERIFY(snapper.snap(QPointF(0.03, 0.02), 0.1).kind != kimbim::Snap::Endpoint);
        QCOMPARE(snapper.snap(QPointF(0.03, 0.02), -1).point, QPointF(0.03, 0.02)); // a typed point stays exact
        snaps->setChecked(true);
        QVERIFY(!w.orthoLocked());
        ortho->setChecked(true);
        QVERIFY(w.orthoLocked());
        ortho->setChecked(false);
    }

    void droppedFilesGoWhereTheyBelong()
    {
        QCOMPARE(kimbim::dropKind(QStringLiteral("a/House.IFC")), QStringLiteral("open"));
        QCOMPARE(kimbim::dropKind(QStringLiteral("a/House.nic")), QStringLiteral("open"));
        QCOMPARE(kimbim::dropKind(QStringLiteral("survey.dwg")), QStringLiteral("underlay"));
        QCOMPARE(kimbim::dropKind(QStringLiteral("scan.jpg")), QStringLiteral("underlay"));
        QCOMPARE(kimbim::dropKind(QStringLiteral("chair.glb")), QStringLiteral("mesh"));
        QCOMPARE(kimbim::dropKind(QStringLiteral("site.laz")), QStringLiteral("cloud"));
        QCOMPARE(kimbim::dropKind(QStringLiteral("notes.docx")), QString());

        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QTemporaryDir dir;
        const QString ifc = dir.filePath(QStringLiteral("dropped.ifc"));
        QVERIFY(w.saveAs(ifc));
        QVERIFY(!w.openDroppedFiles({dir.filePath(QStringLiteral("notes.docx"))}));
        QVERIFY(w.newProject());
        QVERIFY(w.openDroppedFiles({ifc}));
        QVERIFY(w.acceptDrops());
    }

    void commandsPlaceWhereYouClick()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        // a massing box from two corners (quiet: the default 12 m height)
        const QStringList before = w.viewport()->guids();
        w.massingBoxCommand();
        QVERIFY(w.pickingPoints());
        w.pickPointMoved(QPointF(10, 10), 0.01, {});
        w.pickPointAt(QPointF(10, 10), 0.01);
        QVERIFY(w.pickingPoints());
        w.pickPointAt(QPointF(16, 14), 0.01);
        QVERIFY(!w.pickingPoints());
        QCOMPARE(w.selection().size(), 1);
        const QString box = w.selection().first();
        QVERIFY(!before.contains(box));
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(), QStringLiteral("Massing box"));
        // push/pull: the face comes from the clicked face's normal
        QCOMPARE(kimbim::faceFromNormal(0.1, 0.0, 0.99), QStringLiteral("+z"));
        QCOMPARE(kimbim::faceFromNormal(-0.9, 0.2, 0.1), QStringLiteral("-x"));
        QCOMPARE(kimbim::faceFromNormal(0.0, 1.0, 0.0), QStringLiteral("+y"));
        w.pushPullCommand();
        QVERIFY(w.pushPullPicking());
        emit w.viewport()->facePicked(16, 12, 6, 1, 0, 0); // the +X side, quiet: 1 m
        QVERIFY(!w.pushPullPicking());
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(), QStringLiteral("Push/pull"));
        // Esc cancels a pick
        w.massingBoxCommand();
        emit w.viewport()->drawingEnded();
        QVERIFY(!w.pickingPoints());

        // a wall opening where the wall is clicked
        const QString wall = drawWall(w, QPointF(0, 0), QPointF(6, 0));
        QVERIFY(!wall.isEmpty());
        action(w, "actionWallOpening")->trigger();
        QVERIFY(w.pickingPoints());
        w.pickPointAt(QPointF(3, 0.02), 0.1);
        QVERIFY(!w.pickingPoints());
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(), QStringLiteral("Wall opening"));
        // clicking off any wall makes nothing
        const int steps = w.undoHistoryPanel()->current();
        w.setSelection({});
        action(w, "actionWallOpening")->trigger();
        w.pickPointAt(QPointF(50, 50), 0.1);
        QCOMPARE(w.undoHistoryPanel()->current(), steps);
    }

    // D248: MEP and structure live in their own Engineering menu.
    void engineeringMenuHasTheDisciplines()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.findChild<QMenu*>(QStringLiteral("engineeringMenu")));
        for (const char* name : {"actionMepSystems", "actionPlaceMepTerminal", "actionDrainRun", "actionConnectNetwork",
                 "actionAirflowSizing", "actionWaterSizing", "actionDrainageSizing", "actionCreateCircuit",
                 "actionPanelSchedule", "actionAnalyseStructure", "actionShowUtilisation", "actionEngineeringSettings"})
            QVERIFY2(action(w, name), name);
        auto* mepMenu = w.findChild<QMenu*>(QStringLiteral("engineeringMenuMep"));
        for (const char* name : {"actionDuct", "actionPipe", "actionCableTray"})
            QVERIFY2(mepMenu->actions().contains(action(w, name)), name);
        auto* structure = w.findChild<QMenu*>(QStringLiteral("engineeringMenuStructure"));
        QVERIFY(structure->actions().contains(action(w, "actionAnalyticalModel")));
        QVERIFY(!w.findChild<QMenu*>(QStringLiteral("modelMenuMep")));
        // a terminal goes where it is clicked, with its ports, as one step
        QVERIFY(w.newProject());
        const int before = int(w.viewport()->guids().size());
        w.runCommand(action(w, "actionPlaceMepTerminal"));
        QVERIFY(w.pickingPoints());
        w.pickPointAt(QPointF(2, 3), 0.01);
        QCOMPARE(int(w.viewport()->guids().size()), before + 1);
        // D394: the next one is ready to place until Esc
        QVERIFY(w.pickingPoints());
        emit w.viewport()->drawingEnded();
        QVERIFY(!w.pickingPoints());
        // a drain run of three points: two pipes and an elbow
        w.runCommand(action(w, "actionDrainRun"));
        w.pickPointAt(QPointF(0, 0), 0.01);
        w.pickPointAt(QPointF(4, 0), 0.01);
        w.pickPointAt(QPointF(4, 3), 0.01);
        emit w.viewport()->drawingConfirmed();
        QCOMPARE(int(w.viewport()->guids().size()), before + 4);
        // D394: sprinklers and flexible runs are clicked too; the toolbar can show them (D407)
        QCOMPARE(w.toolPalette()->actions(QStringLiteral("mep")).size(), 7);
        w.runCommand(action(w, "actionSprinklerHead"));
        w.pickPointAt(QPointF(1, 1), 0.01);
        w.pickPointAt(QPointF(1, 5), 0.01);
        QCOMPARE(int(w.viewport()->guids().size()), before + 6);
        w.runCommand(action(w, "actionFlexRun")); // another command ends the placing
        w.pickPointAt(QPointF(8, 0), 0.01);
        w.pickPointAt(QPointF(8, 2), 0.01);
        QVERIFY(!w.pickingPoints());
        QCOMPARE(int(w.viewport()->guids().size()), before + 7);
        // D396: a diagram without a frame says so; with one it stands over the 3D view until the next edit
        action(w, "actionDiagramMy")->trigger();
        QVERIFY(!w.modelView()->hasDiagramOverlay() && action(w, "actionDiagramNone")->isChecked());
        auto& py = kimbim::PythonEngine::instance();
        const QString level = w.levelsBar()->activeStorey();
        const auto type = [&py](const char* fn) {
            return py.callJson(fn, {}, nullptr).object().value("types").toArray().first().toObject().value("guid").toString();
        };
        const QString column = type("column_types"), beam = type("beam_types");
        for (const char* x : {"0", "4"})
            QVERIFY(py.callJson("create_column", {level, column, x, "20", "3"}, nullptr).object().value("ok").toBool());
        QVERIFY(py.callJson("create_beam", {level, beam, "0", "20", "4", "20", "3"}, nullptr).object().value("ok").toBool());
        action(w, "actionDiagramMy")->trigger();
        QVERIFY(w.modelView()->hasDiagramOverlay() && action(w, "actionDiagramMy")->isChecked());
        w.runCommand(action(w, "actionSprinklerHead"));
        w.pickPointAt(QPointF(2, 2), 0.01);
        QVERIFY(!w.modelView()->hasDiagramOverlay() && action(w, "actionDiagramNone")->isChecked());
        emit w.viewport()->drawingEnded();
        QVERIFY(action(w, "actionNaturalVentilation"));
        // utilisation colours toggle on an unanalysed model without trouble
        action(w, "actionShowUtilisation")->trigger();
        action(w, "actionShowUtilisation")->trigger();
    }

    void mepRunsContinueFromPointToPoint()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        const int before = int(w.viewport()->guids().size());
        w.runCommand(action(w, "actionDuct"));
        QVERIFY(w.pickingPoints());
        w.pickPointAt(QPointF(0, 0), 0.01);
        w.pickPointAt(QPointF(5, 0), 0.01);
        w.pickPointAt(QPointF(5, 4), 0.01);
        QVERIFY(w.pickingPoints()); // until Enter
        emit w.viewport()->drawingConfirmed();
        QVERIFY(!w.pickingPoints());
        QCOMPARE(int(w.viewport()->guids().size()), before + 3); // two segments and the elbow
        QCOMPARE(rows(w.undoHistoryPanel()->list()).mid(1), (QStringList{"Duct"})); // one step
        w.runCommand(action(w, "actionDuct"));
        emit w.viewport()->drawingEnded(); // Esc cancels
        QVERIFY(!w.pickingPoints());
        QCOMPARE(w.undoHistoryPanel()->current(), 1);
        for (const char* name : {"engineeringMenuMep", "modelMenuFinishes"})
            QVERIFY2(w.findChild<QMenu*>(QLatin1String(name)), name);
        // finishes need rooms selected; a shaft needs slabs to cut
        w.setSelection({});
        w.runCommand(action(w, "actionFloorFinish"));
        QCOMPARE(w.undoHistoryPanel()->current(), 1);
        w.runCommand(action(w, "actionShaft"));
        w.pickPointAt(QPointF(1, 1), 0.01);
        w.pickPointAt(QPointF(2, 2), 0.01);
        QCOMPARE(w.undoHistoryPanel()->current(), 1); // no slab there: nothing cut
    }

    void openEndedPicksFinishWithEnter()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        w.runCommand(action(w, "actionKerb"));
        w.pickPointAt(QPointF(0, 0), 0.01);
        emit w.viewport()->drawingConfirmed(); // one point is not a kerb yet
        QVERIFY(w.pickingPoints());
        w.pickPointAt(QPointF(4, 0), 0.01);
        w.pickPointAt(QPointF(4, 3), 0.01);
        QVERIFY(w.pickingPoints());
        emit w.viewport()->drawingConfirmed();
        QVERIFY(!w.pickingPoints());
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(), QStringLiteral("Kerb"));
        w.runCommand(action(w, "actionPlantingArea"));
        for (const QPointF& p : {QPointF(10, 0), QPointF(12, 0), QPointF(12, 2)})
            w.pickPointAt(p, 0.01);
        emit w.viewport()->drawingConfirmed();
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(), QStringLiteral("Planting area"));
        // a terrain from clicked survey points (quiet: at the level's height)
        w.runCommand(action(w, "actionTerrainPoints"));
        for (const QPointF& p : {QPointF(-20, -20), QPointF(20, -20), QPointF(20, 20), QPointF(-20, 20)})
            w.pickPointAt(p, 0.01);
        emit w.viewport()->drawingConfirmed();
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(), QStringLiteral("Terrain"));
        // an area label: the outline's area as text
        w.runCommand(action(w, "actionAreaLabel"));
        for (const QPointF& p : {QPointF(30, 0), QPointF(34, 0), QPointF(34, 2)})
            w.pickPointAt(p, 0.01);
        emit w.viewport()->drawingConfirmed();
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(), QStringLiteral("Area label"));
        // a handrail on the selected wall
        const QString wall = drawWall(w, QPointF(0, 10), QPointF(5, 10));
        w.setSelection({wall});
        w.runCommand(action(w, "actionWallHandrail"));
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(),
            kimbim::commandText(action(w, "actionWallHandrail")).remove(QStringLiteral("...")).trimmed());
    }

    void phasesHideWhatIsNotBuiltYet()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QVERIFY(w.findChild<QMenu*>(QStringLiteral("phasesMenu")));
        const QString wall = drawWall(w);
        w.setSelection({wall});
        w.assignPhaseDialog(); // quiet: created in the current phase, New Construction
        QVERIFY(!w.viewport()->isElementHidden(wall));
        QVERIFY(w.setPhaseView(QStringLiteral("Existing"), QStringLiteral("all")));
        QVERIFY(w.viewport()->isElementHidden(wall)); // not built yet
        action(w, "actionShowAll")->trigger();
        QVERIFY(w.viewport()->isElementHidden(wall)); // Show all does not undo the phase filter
        QVERIFY(w.setPhaseView(QStringLiteral("New Construction"), QStringLiteral("new")));
        QVERIFY(!w.viewport()->isElementHidden(wall));
        QVERIFY(!w.setPhaseView(QStringLiteral("Nope"), QStringLiteral("all")));
    }

    void modelsEditInPlaceAndTravelThroughTheLibrary()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        const QString level = w.levelsBar()->activeStorey();
        QVERIFY(!w.editInstanceInPlace(true)); // nothing selected
        QVERIFY(w.createModel(QStringLiteral("Unit")));
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        w.levelsBar()->setActive(level);
        w.setTool(kimbim::MainWindow::Tool::PlaceModel);
        QVERIFY(w.placeModelAt(QPointF(10, 0), false));
        w.setTool(kimbim::MainWindow::Tool::None);
        const QString part = w.viewport()->guids().last();
        w.setSelection({part});
        QVERIFY(w.editInstanceInPlace(true));
        QVERIFY(w.editInstanceInPlace(false));
        QTemporaryDir dir;
        QVERIFY(w.saveModelToLibrary(dir.path()));
        QVERIFY(QDir(dir.path()).entryList({QStringLiteral("*.nicmodel.ifc")}).size() == 1);
        QVERIFY(w.newProject());
        QVERIFY(w.loadModelFromLibrary(dir.filePath(QDir(dir.path()).entryList({QStringLiteral("*.nicmodel.ifc")}).first())));
    }

    void nodeGraphBuildsWiresAndRuns()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        std::unique_ptr<kimbim::NodeGraphDialog> d(w.makeGraphDialog(QString()));
        const int number = d->addNode(QStringLiteral("number"), QPointF(0, 0), QJsonObject{{"value", 4}});
        const int times = d->addNode(QStringLiteral("multiply"), QPointF(250, 0), QJsonObject{{"b", 2.5}});
        const int box = d->addNode(QStringLiteral("massing"), QPointF(500, 0),
            QJsonObject{{"x", 0}, {"y", 0}, {"depth", 6}, {"height", 3}});
        QVERIFY(number && times && box);
        QCOMPARE(d->addNode(QStringLiteral("nope"), QPointF()), 0);
        // wire with the scene interaction: from the number's output to the multiply's "a" input
        const QJsonObject before = d->graph();
        auto portCentre = [&](int node, bool out, const QString& arg) {
            for (QGraphicsItem* item : d->view()->scene()->items())
                if (item->data(0).toInt() == node)
                    for (QGraphicsItem* child : item->childItems())
                        if (auto* port = dynamic_cast<QGraphicsEllipseItem*>(child)) {
                            const QPointF c = port->sceneBoundingRect().center();
                            const bool isOut = port->rect().x() > 100;
                            if (out == isOut && (out || child == item->childItems().at(1 + int(QStringList{"a", "b"}.indexOf(arg)) * 2)))
                                return c;
                        }
            return QPointF();
        };
        QVERIFY(d->startWire(portCentre(number, true, {})));
        QVERIFY(d->finishWire(portCentre(times, false, QStringLiteral("a"))));
        QCOMPARE(d->linkCount(), 1);
        QVERIFY(d->link(times, box, QStringLiteral("width")));
        QVERIFY(!d->link(box, box, QStringLiteral("x"))); // no self wires
        QVERIFY(!d->link(times, box, QStringLiteral("nope")));
        QCOMPARE(d->graph().value("links").toArray().size(), 2);
        QCOMPARE(d->onSave(QStringLiteral("Graph box"), d->graph()), QString());
        QCOMPARE(d->onRun(QStringLiteral("Graph box")), QString());
        QCOMPARE(rows(w.undoHistoryPanel()->list()).last(), QStringLiteral("Graph box"));
        // reopened, the saved script is the same graph
        std::unique_ptr<kimbim::NodeGraphDialog> again(w.makeGraphDialog(QStringLiteral("Graph box")));
        QCOMPARE(again->nodeCount(), 3);
        QCOMPARE(again->linkCount(), 2);
        d->removeNode(times);
        QCOMPARE(d->linkCount(), 0);
        Q_UNUSED(before);
    }

    void typedLengthsTakeSumsUnitsAndFeetInches()
    {
        using kimbim::units::evaluate;
        auto approx = [](std::optional<double> v, double want) { return v && std::abs(*v - want) < 1e-9; };
        QVERIFY(approx(evaluate(QStringLiteral("3.6")), 3.6));
        QVERIFY(approx(evaluate(QStringLiteral("3,6")), 3.6));
        QVERIFY(approx(evaluate(QStringLiteral("3.6/2")), 1.8));
        QVERIFY(approx(evaluate(QStringLiteral("(1+2)*0.5")), 1.5));
        QVERIFY(approx(evaluate(QStringLiteral("-0.3")), -0.3));
        QVERIFY(approx(evaluate(QStringLiteral("3600mm")), 3.6));        // a unit converts to the default (m)
        QVERIFY(approx(evaluate(QStringLiteral("1m + 250 mm")), 1.25));
        QVERIFY(approx(evaluate(QStringLiteral("12'")), 12 * 0.3048));
        QVERIFY(approx(evaluate(QStringLiteral("5'6\"")), 5 * 0.3048 + 6 * 0.0254));
        QVERIFY(approx(evaluate(QStringLiteral("5' 6")), 5 * 0.3048 + 6 * 0.0254));
        QVERIFY(approx(evaluate(QStringLiteral("5'-6 1/2\"")), 5 * 0.3048 + 6.5 * 0.0254));
        QVERIFY(approx(evaluate(QStringLiteral("12' - 3'")), 9 * 0.3048)); // feet minus feet subtracts
        QVERIFY(approx(evaluate(QStringLiteral("2.5m*2")), 5.0));
        QVERIFY(approx(evaluate(QStringLiteral("1200"), 0.001), 1200));  // default mm: a plain number stays
        QVERIFY(approx(evaluate(QStringLiteral("1.2m"), 0.001), 1200));
        QVERIFY(approx(evaluate(QStringLiteral("10'"), 0.3048), 10));
        QVERIFY(!evaluate(QStringLiteral("abc")));
        QVERIFY(!evaluate(QStringLiteral("3+")));
        QVERIFY(!evaluate(QStringLiteral("2m*2m"))); // an area is not a length
        QVERIFY(!evaluate(QStringLiteral("1/0")));
        QVERIFY(!evaluate(QStringLiteral("")));
    }

    void lengthFieldsShowAndTakeTheProjectUnit()
    {
        kimbim::units::setProject(QStringLiteral("mm"), 0);
        kimbim::LengthSpinBox box;
        box.setRange(0, 100);
        box.setValue(2.4);
        QCOMPARE(box.value(), 2.4); // always metres
        QCOMPARE(box.text(), QLocale().toString(2400.0, 'f', 0) + QStringLiteral(" mm"));
        box.findChild<QLineEdit*>()->setText(QStringLiteral("2400+150"));
        box.interpretText();
        QCOMPARE(box.value(), 2.55);
        box.findChild<QLineEdit*>()->setText(QStringLiteral("10'"));
        box.interpretText();
        QVERIFY(std::abs(box.value() - 3.048) < 1e-6);
        kimbim::units::setProject(QStringLiteral("ft"), 2);
        QCOMPARE(box.text(), QLocale().toString(10.0, 'f', 2) + QStringLiteral(" ft")); // follows the project
        kimbim::units::setProject(QStringLiteral("m"), 2);
        QCOMPARE(box.text(), QLocale().toString(3.05, 'f', 2) + QStringLiteral(" m"));
    }

    void sheetsPrintToAPdfPrinter()
    {
        const QByteArray svg = "<svg xmlns='http://www.w3.org/2000/svg' width='420mm' height='297mm' "
                               "viewBox='0 0 420 297'><rect x='10' y='10' width='400' height='277' "
                               "fill='none' stroke='black'/></svg>";
        QTemporaryDir dir;
        QPrinter printer(QPrinter::HighResolution);
        printer.setOutputFormat(QPrinter::PdfFormat);
        printer.setOutputFileName(dir.filePath(QStringLiteral("sheet.pdf")));
        QString error;
        QVERIFY2(kimbim::printSvg(svg, 420, 297, &printer, &error), qPrintable(error));
        QCOMPARE(printer.pageLayout().orientation(), QPageLayout::Landscape);
        QFile pdf(dir.filePath(QStringLiteral("sheet.pdf")));
        QVERIFY(pdf.open(QIODevice::ReadOnly));
        QVERIFY(pdf.read(4) == "%PDF");
        QVERIFY(!kimbim::printSvg("not svg", 10, 10, &printer, &error));
    }
};

QTEST_MAIN(TestQolTools)
#include "test_qol_tools.moc"
