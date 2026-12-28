// SPDX-License-Identifier: GPL-3.0-or-later
// MainWindow wiring: visibility actions act on the viewport selection (no window shown).
#include <QAction>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QScreen>
#include <QSignalSpy>
#include <QSlider>
#include <QFileInfo>
#include <QScopeGuard>
#include <QTemporaryDir>
#include <QStandardPaths>
#include <QToolButton>
#include <QImage>
#include <QFileSystemWatcher>
#include <QImage>
#include <QtTest>

#include <algorithm>
#include <cmath>

#include "CombineDialog.h"
#include "DockLayout.h"
#include "ModelTreePanel.h"
#include "ModifyTool.h"
#include "StatusStrip.h"
#include "ToolOptionsBar.h"
#include "ToolPalette.h"
#include "TitleBar.h"
#include <QComboBox>
#include <QColor>
#include <QCryptographicHash>
#include <QDialog>
#include <QDialogButtonBox>
#include <QLineEdit>
#include <QLocale>
#include <QSpinBox>
#include <QLabel>
#include <QDoubleSpinBox>
#include <QMenu>
#include <QStatusBar>
#include <QToolBar>
#include <QMenuBar>
#include <QToolButton>
#include <QAbstractButton>
#include <DockManager.h>
#include <DockWidget.h>
#include <DockAreaWidget.h>
#include <DockAreaTitleBar.h>
#include <QScrollArea>
#include <QTabWidget>
#include "GitDialog.h"
#include "DrawingView.h"
#include "PythonEngine.h"
#include <QPushButton>
#include <QTableWidget>
#include "DrawingsPanel.h"
#include "SheetsPanel.h"
#include "SheetDialog.h"
#include "SchedulesDialog.h"
#include <QCheckBox>
#include "ElementBatch.h"
#include "LevelsBar.h"
#include "HostTool.h"
#include "Graphics.h"
#include "MainWindow.h"
#include "LibraryPanel.h"
#include "Snapper.h"
#include "PropertiesPanel.h"
#include "PolygonTool.h"
#include "ProjectSettingsDialog.h"
#include "GripTool.h"
#include "RotateTool.h"
#include "TwoPointTool.h"
#include "WallTool.h"
#include "PythonEngine.h"
#include "Viewport.h"

namespace {

Handle(kimbim::ElementBatch) batch(int n)
{
    kimbim::MeshChunk c;
    c.voff.push_back(0);
    c.toff.push_back(0);
    for (int e = 0; e < n; ++e) {
        c.guids << QStringLiteral("g%1").arg(e);
        c.types << QStringLiteral("IfcWall");
        const float x = float(e);
        const float v[] = {x, 0, 0, x + 0.5f, 0, 0, x, 0.5f, 1};
        c.verts.insert(c.verts.end(), std::begin(v), std::end(v));
        const uint32_t base = uint32_t(e * 3);
        c.tris.insert(c.tris.end(), {base, base + 1, base + 2});
        c.voff.push_back(uint32_t(c.verts.size() / 3));
        c.toff.push_back(uint32_t(c.tris.size() / 3));
    }
    return new kimbim::ElementBatch(std::move(c));
}

QAction* action(kimbim::MainWindow& w, const char* name)
{
    QAction* a = w.findChild<QAction*>(QString::fromLatin1(name));
    if (!a)
        qFatal("missing action %s", name);
    return a;
}

} // namespace

class TestMainWindow : public QObject {
    Q_OBJECT
private slots:
    void initTestCase() { QStandardPaths::setTestModeEnabled(true); }

    // D71: the 3D view, drawings and sheets are center tabs; the panels are tabbed on the right.
    void viewsAndPanelsLiveInTheDockLayout()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        kimbim::DockLayout* dock = w.dockLayout();
        QVERIFY(dock->view("3d"));
        QVERIFY(!dock->manager()->findDockWidget("3d")->features().testFlag(ads::CDockWidget::DockWidgetClosable));
        for (const char* panel : {"tree", "properties", "layers", "history", "drawings", "sheets"})
            QVERIFY2(dock->manager()->findDockWidget(QLatin1String(panel)), panel);
        QCOMPARE(w.currentViewKey(), QString("3d"));
        const QString south = w.drawingGuid(QStringLiteral("South Elevation"));
        QVERIFY(w.openDrawing(south));
        QCOMPARE(w.currentViewKey(), south);
        emit dock->closeRequested(south); // the tab's x
        QVERIFY(!w.drawingView(south));
        QVERIFY(!dock->view(south));
        QCOMPARE(w.currentViewKey(), QString("3d"));
        emit dock->closeRequested("3d"); // never closes
        QVERIFY(dock->view("3d"));
    }

    // D241: new projects follow the schema preference; File > Change IFC schema writes a plain model to a new
    // file in the other schema and opens it, leaving the first file as it was.
    void ifc4x3ProjectsAndSchemaChange()
    {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        kimbim::MainWindow w(nullptr, true);
        const auto reset = qScopeGuard([&w] {
            w.preferences().setValue(QStringLiteral("new_project_schema"), QStringLiteral("IFC4"));
        });
        QVERIFY(w.findChild<QAction*>(QStringLiteral("actionChangeSchema")));
        QCOMPARE(w.findChildren<QAction*>(QStringLiteral("actionExportIfc")).size(), 1); // was listed twice
        w.preferences().setValue(QStringLiteral("new_project_schema"), QStringLiteral("IFC4X3"));
        QVERIFY(w.newProject());
        auto info = kimbim::PythonEngine::instance().callJson("schema_info", {}).object();
        QCOMPARE(info.value("schema").toString(), QStringLiteral("IFC4X3"));
        const QString first = tmp.filePath(QStringLiteral("site.ifc"));
        QVERIFY(w.saveAs(first));
        const QString second = tmp.filePath(QStringLiteral("site-IFC4.ifc"));
        QVERIFY(w.changeSchema(QStringLiteral("IFC4"), second));
        QTRY_COMPARE_WITH_TIMEOUT(kimbim::PythonEngine::instance().callJson("schema_info", {}).object()
                                      .value("schema").toString(), QStringLiteral("IFC4"), 60000);
        QVERIFY(QFileInfo::exists(second));
        QFile original(first);
        QVERIFY(original.open(QIODevice::ReadOnly));
        QVERIFY(original.read(4096).contains("IFC4X3"));
    }

    // D76: View > Views turns the active view; View > Perspective toggles it; their shortcuts are
    // used by nothing else in the window.
    void presetViewsAndPerspectiveFromTheViewMenu()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        kimbim::Viewport* v = w.viewport();
        action(w, "actionViewFront")->trigger();
        QVERIFY(v->view()->Camera()->Direction().Y() > 0.999); // from the south, looking north
        action(w, "actionViewTop")->trigger();
        QVERIFY(v->view()->Camera()->Direction().Z() < -0.999);
        action(w, "actionHomeView")->trigger();
        QVERIFY(v->view()->Camera()->Direction().Z() < -0.5 && v->view()->Camera()->Direction().X() < 0);
        QAction* perspective = action(w, "actionPerspective");
        perspective->trigger();
        QVERIFY(v->isPerspective());
        QVERIFY(perspective->isChecked());
        QVERIFY(!v->view()->Camera()->IsOrthographic());
        perspective->trigger();
        QVERIFY(!v->isPerspective());
        QVERIFY(!perspective->isChecked());

        QHash<QString, QStringList> owners; // shortcut -> actions using it
        for (QAction* a : w.findChildren<QAction*>())
            for (const QKeySequence& k : a->shortcuts())
                owners[k.toString()] << a->objectName();
        QStringList mine{"actionHomeView", "actionPerspective"};
        for (const char* id : {"Top", "Bottom", "Front", "Back", "Left", "Right", "SW", "SE", "NE", "NW"})
            mine << QStringLiteral("actionView") + QLatin1String(id);
        for (const QString& name : mine) {
            const QAction* a = action(w, name.toLatin1().constData());
            QVERIFY2(!a->shortcut().isEmpty(), qPrintable(name));
            QVERIFY2(owners.value(a->shortcut().toString()).size() == 1,
                qPrintable(name + QLatin1String(": ") + owners.value(a->shortcut().toString()).join(QLatin1Char(','))));
        }
    }

    // The rework is for room: the model view gets most of the width; the side columns stay narrow.
    void theModelViewGetsMostOfTheWidth()
    {
        kimbim::MainWindow w(nullptr, true);
        if (w.screen()->availableGeometry().width() < 1600)
            QSKIP("the offscreen screen is narrower than the window this test needs");
        w.resize(1600, 1000);
        w.show();
        QCoreApplication::processEvents();
        const int center = w.dockLayout()->view("3d")->width();
        QVERIFY2(center >= int(0.6 * w.width()), qPrintable(QStringLiteral("%1 of %2").arg(center).arg(w.width())));
    }

    // A panel closed with its x comes back from View > Panels.
    void closedPanelsComeBackFromTheViewMenu()
    {
        kimbim::MainWindow w(nullptr, true);
        w.show();
        ads::CDockWidget* tree = w.dockLayout()->manager()->findDockWidget("tree");
        tree->closeDockWidget();
        QVERIFY(tree->isClosed());
        QMenu* panels = w.findChild<QMenu*>(QStringLiteral("panelsMenu"));
        QVERIFY(panels && panels->actions().contains(tree->toggleViewAction()));
        tree->toggleViewAction()->trigger();
        QVERIFY(!tree->isClosed());
    }

    void layoutRestoreSkipsUnknownAndOffscreen()
    {
        QByteArray saved;
        {
            kimbim::MainWindow w(nullptr, true);
            QVERIFY(w.newProject());
            QVERIFY(w.openDrawing(w.drawingGuid(QStringLiteral("North Elevation"))));
            saved = w.dockLayout()->saveLayout();
        }
        kimbim::MainWindow w(nullptr, true); // a new session: that drawing tab doesn't exist here
        QVERIFY(w.newProject());
        w.dockLayout()->restoreLayout(saved); // never throws, never loses the 3D tab
        QVERIFY(w.dockLayout()->view("3d"));
        QVERIFY(!w.dockLayout()->restoreLayout(QByteArray("garbage")));
        QVERIFY(w.dockLayout()->view("3d"));
        QVERIFY(w.dockLayout()->manager()->findDockWidget("tree"));
    }

    // D98: Archicad's construction grid: drawn in plan tabs only, snapped to when Grid snap is on.
    void constructionGridInPlansAndGridSnap()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        auto* show = w.findChild<QAction*>(QStringLiteral("actionConstructionGrid"));
        auto* snap = w.findChild<QAction*>(QStringLiteral("actionGridSnap"));
        QVERIFY(show && snap);
        show->setChecked(true);
        snap->setChecked(false);
        kimbim::Viewport* plan = w.openPlanTab(w.levelsBar()->activeStorey());
        QVERIFY(plan->constructionLineCount() > 0);
        QCOMPARE(w.modelView()->constructionLineCount(), 0); // 3D: no grid
        QCOMPARE(w.wallTool()->snapper().snapGridStep(), 0.0);
        auto* button = w.findChild<QToolButton*>(QStringLiteral("actionGridSnapButton"));
        QVERIFY(button); // on the status strip
        QCOMPARE(button->defaultAction(), snap);
        QVERIFY(w.setConstructionGrid(2.0, 2, 0.0, QPointF(0.5, 0.5)));
        QCOMPARE(w.projectSettings().value("construction_grid").toObject().value("spacing").toDouble(), 2.0);
        snap->setChecked(true);
        QCOMPARE(w.wallTool()->snapper().snapGridStep(), 1.0);
        const kimbim::Snap s = w.wallTool()->snapper().snap(QPointF(1.4, 2.3), 0.01);
        QVERIFY(std::abs(s.point.x() - 1.5) < 1e-9 && std::abs(s.point.y() - 2.5) < 1e-9);
        const int before = plan->constructionLineCount();
        snap->setChecked(false);
        w.setTool(kimbim::MainWindow::Tool::Wall); // a wall far past the grid: the grid grows to cover it
        w.wallTool()->click({0, 0});
        w.wallTool()->click({120, 0});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(plan->constructionLineCount() > before);
        show->setChecked(false);
        QCOMPARE(plan->constructionLineCount(), 0);
        snap->setChecked(false);
        show->setChecked(true);
        QVERIFY(w.close());
    }

    // D98: a slab's corners with the Stretch tool: move one, add one on an edge, delete one.
    void slabCornersByStretch()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        auto& py = kimbim::PythonEngine::instance();
        const QString floor = py.callJson("slab_types", {}, nullptr).object().value("types").toArray().first()
            .toObject().value("guid").toString();
        const QString slab = py.callJson("create_slab", {w.levelsBar()->activeStorey(), floor,
            QStringLiteral("[[0,0],[4,0],[4,4],[0,4]]"), QStringLiteral("0")}, nullptr).object().value("guid").toString();
        auto corners = [&] {
            return py.callJson("slab_outline", {slab}, nullptr).object().value("points").toArray().size();
        };
        QVERIFY(w.draftGripClick({2, 0}, 0.1, false)); // the bottom edge's middle: a new corner, picked up
        QVERIFY(w.draftGripClick({2, -1}, 0.1, false)); // put down below
        QCOMPARE(corners(), 5);
        QVERIFY(w.draftGripClick({2, -1}, 0.1, false, true)); // Ctrl+click: deleted
        QCOMPARE(corners(), 4);
        QVERIFY(w.close());
    }

    // D218: Alt+click a drafting or slab edge's middle to curve it, again to straighten it.
    void curvedEdgesByStretch()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        auto& py = kimbim::PythonEngine::instance();
        const QString level = w.levelsBar()->activeStorey();
        const QString floor = py.callJson("slab_types", {}, nullptr).object().value("types").toArray().first()
            .toObject().value("guid").toString();
        const QString slab = py.callJson("create_slab", {level, floor,
            QStringLiteral("[[0,0],[4,0],[4,4],[0,4]]"), QStringLiteral("0")}, nullptr).object().value("guid").toString();
        auto slabBulges = [&] {
            for (const auto& v : py.callJson("slab_outlines", {level}, nullptr).object().value("slabs").toArray())
                if (v.toObject().value("guid").toString() == slab)
                    return v.toObject().value("bulges").toArray();
            return QJsonArray();
        };
        QVERIFY(slabBulges().isEmpty());
        QVERIFY(w.draftGripClick({2, 0}, 0.1, false, false, true)); // Alt+click the bottom edge: curve it
        QCOMPARE(slabBulges().size(), 4);
        QVERIFY(std::abs(slabBulges().at(0).toDouble() - 0.5) < 1e-9);
        QVERIFY(w.draftGripClick({2, 1}, 0.2, false, false, true)); // Alt+click the arc's middle: straighten
        QVERIFY(std::abs(slabBulges().at(0).toDouble()) < 1e-9);

        const QString line = py.callJson("add_drafting", {level, QStringLiteral("polyline"),
            QStringLiteral("[[0,5],[4,5],[4,8],[0,8]]"), QStringLiteral("{\"closed\":true}")}, nullptr)
            .object().value("guid").toString();
        auto lineBulges = [&] {
            for (const auto& v : py.callJson("annotations", {level}, nullptr).object().value("annotations").toArray())
                if (v.toObject().value("guid").toString() == line)
                    return v.toObject().value("bulges").toArray();
            return QJsonArray();
        };
        QVERIFY(w.draftGripClick({2, 5}, 0.1, false, false, true));
        QCOMPARE(lineBulges().size(), 4);
        QVERIFY(std::abs(lineBulges().at(0).toDouble() - 0.5) < 1e-9);
        QVERIFY(w.close());
    }

    // D98: a picture standing in the model, its picture on its faces.
    void pictureIn3d()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QTemporaryDir dir;
        const QString path = dir.filePath(QStringLiteral("tree.png"));
        QImage img(20, 40, QImage::Format_RGB32);
        img.fill(Qt::darkGreen);
        QVERIFY(img.save(path));
        const int before = w.viewport()->elementCount();
        QVERIFY(w.placePicture3d(path, 2.0, QPointF(1, 1)));
        QCOMPARE(w.viewport()->elementCount(), before + 1);
        QCOMPARE(w.selection().size(), 1);
        QVERIFY(w.close());
    }

    // D96: the sun's place drives the 3D light.
    void sunPosition()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QVERIFY(w.setSun(QJsonObject{{"mode", "custom"}, {"azimuth", 90.0}, {"altitude", 30.0}}));
        const gp_Dir d = w.viewport()->scene()->sunDirection(); // light travels from the east, downwards
        QVERIFY(d.X() < -0.8 && std::abs(d.Y()) < 1e-6 && d.Z() < -0.4);
        QVERIFY(!w.setSun(QJsonObject{{"altitude", 120.0}}));
        QVERIFY(w.close());
    }

    // D98: Resize the selection about its middle.
    void resizeSelection()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({4, 0});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        w.setSelection(w.viewport()->guids());
        QVERIFY(w.resizeSelection(1.5));
        const QJsonObject dims = kimbim::PythonEngine::instance().callJson("properties_multi",
            {QStringLiteral("[\"%1\"]").arg(w.viewport()->guids().first())}, nullptr).object().value("psets").toObject()
            .value("Dimensions").toObject();
        QVERIFY(std::abs(dims.value("Length").toObject().value("value").toDouble() - 6.0) < 1e-6);
        QVERIFY(!w.resizeSelection(1.0));
        QVERIFY(w.close());
    }

    // D98: Automatic Dimensioning of the selected walls.
    void autoDimensionWalls()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QVERIFY(!w.autoDimension(0.8)); // nothing selected
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->click({5, 4});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        w.setSelection(w.viewport()->guids());
        QVERIFY(w.autoDimension(0.8));
        int dims = 0;
        for (const auto& v : kimbim::PythonEngine::instance().callJson("annotations", {w.levelsBar()->activeStorey()},
                 nullptr).object().value("annotations").toArray())
            dims += v.toObject().value("kind").toString() == QLatin1String("dimension");
        QCOMPARE(dims, 2);
        QVERIFY(w.close());
    }

    // D97: Archicad's Favourites: the Wall tool's settings saved by name and applied again.
    void favourites()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        auto* height = w.findChild<QDoubleSpinBox*>(QStringLiteral("wallHeight"));
        auto* reference = w.findChild<QComboBox*>(QStringLiteral("wallReference"));
        auto* geometry = w.findChild<QComboBox*>(QStringLiteral("wallGeometry"));
        height->setValue(4.25);
        reference->setCurrentIndex(reference->findData(QStringLiteral("Core centre")));
        geometry->setCurrentIndex(geometry->findData(QStringLiteral("curved")));
        QVERIFY(w.saveFavourite(QStringLiteral("Tall curved")));
        QVERIFY(w.favouriteNames().contains(QStringLiteral("Tall curved")));
        height->setValue(2.5);
        reference->setCurrentIndex(0);
        geometry->setCurrentIndex(0);
        w.setTool(kimbim::MainWindow::Tool::Slab);
        QVERIFY(w.favouriteNames().isEmpty()); // the slab tool has none
        QVERIFY(w.favouriteNames(false).contains(QStringLiteral("Tall curved")));
        QVERIFY(w.applyFavourite(QStringLiteral("Tall curved"))); // back to the wall tool, as saved
        QCOMPARE(w.tool(), kimbim::MainWindow::Tool::Wall);
        QCOMPARE(height->value(), 4.25);
        QCOMPARE(reference->currentData().toString(), QStringLiteral("Core centre"));
        QVERIFY(w.wallTool()->curved());
        QVERIFY(w.projectSettings().value("favourites").toObject().contains(QStringLiteral("Tall curved")));
        QVERIFY(w.deleteFavourite(QStringLiteral("Tall curved")));
        QVERIFY(w.favouriteNames(false).isEmpty());
        // an object and its parameters
        QVERIFY(w.chooseObject(QStringLiteral("table"), {{"width", 2.2}}));
        QVERIFY(w.saveFavourite(QStringLiteral("Long table")));
        QVERIFY(w.chooseObject(QStringLiteral("chair"), {}));
        QVERIFY(w.applyFavourite(QStringLiteral("Long table")));
        QCOMPARE(w.libraryPanel()->currentObject(), QStringLiteral("table"));
        QVERIFY(w.currentObjectVersion().isEmpty()); // D100: its Custom values, remembered as the last used
        QCOMPARE(w.projectSettings().value("object_last_used").toObject().value("table").toObject()
                     .value("values").toObject().value("width").toDouble(), 2.2);
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.close());
    }

    // D97: the Wall tool's Curved geometry method: start, end, a point on the arc.
    void curvedWalls()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        auto* geometry = w.findChild<QComboBox*>(QStringLiteral("wallGeometry"));
        QVERIFY(geometry);
        geometry->setCurrentIndex(geometry->findData(QStringLiteral("curved")));
        QVERIFY(w.wallTool()->curved());
        w.wallTool()->click({4, 0});
        w.wallTool()->click({-4, 0});
        w.wallTool()->move({0, 4}); // the arc's preview through the pointer
        QVERIFY(w.wallTool()->arcPreview().size() > 3);
        w.wallTool()->click({0, 4});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        const QStringList walls = w.viewport()->guids();
        QCOMPARE(walls.size(), 1);
        const QJsonObject dims = kimbim::PythonEngine::instance().callJson("properties_multi",
            {QStringLiteral("[\"%1\"]").arg(walls.first())}, nullptr).object().value("psets").toObject()
            .value("Dimensions").toObject();
        const double length = dims.value("Length").toObject().value("value").toDouble();
        QVERIFY2(length > 10.0 && length < M_PI * 4 + 0.5, qPrintable(QString::number(length))); // an arc, not the 8 m chord
        const auto pts = kimbim::WallTool::arcPoints({1, 0}, {0, 1}, {-1, 0}, 4);
        QCOMPARE(pts.size(), 5);
        QVERIFY(std::hypot(pts[2].x(), pts[2].y() - 1.0) < 1e-9);
        QVERIFY(w.close());
    }

    // D98: Trace & Reference: the level below's plan under the active level's.
    void traceTheLevelBelow()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        auto& py = kimbim::PythonEngine::instance();
        const QString l1 = w.levelsBar()->activeStorey();
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({6, 0});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.addLevel(QStringLiteral("Upper"), 30.0));
        QString l2;
        for (const auto& v : py.callJson("storeys", {}, nullptr).object().value("storeys").toArray())
            if (v.toObject().value("name").toString() == QLatin1String("Upper"))
                l2 = v.toObject().value("guid").toString();
        QVERIFY(!l2.isEmpty());
        w.levelsBar()->setActive(l1);
        QVERIFY(w.levelsBar()->step(1)); // the next level up (the top one may be another)
        QVERIFY(w.levelsBar()->activeStorey() != l1);
        w.levelsBar()->setActive(l1);
        w.findChild<QAction*>(QStringLiteral("actionLevelUp"))->trigger(); // D98: Ctrl+Up
        const QString above = w.levelsBar()->activeStorey();
        QVERIFY(above != l1);
        w.findChild<QAction*>(QStringLiteral("actionLevelDown"))->trigger();
        QCOMPARE(w.levelsBar()->activeStorey(), l1);
        QVERIFY(!w.levelsBar()->step(-1)); // the bottom
        QCOMPARE(w.traceSegments(l2), 0); // off by default
        w.setTraceMode(QStringLiteral("below"));
        QVERIFY(w.findChild<QAction*>(QStringLiteral("actionTraceBelow"))->isChecked());
        QVERIFY(w.traceSegments(l2) > 0);
        w.levelsBar()->setActive(l2); // drawing on the upper level snaps to the traced wall's ends
        QVERIFY(w.wallTool()->snapper().underlays());
        QPointF end;
        QVERIFY(w.wallTool()->snapper().underlays()->endpoint(QPointF(6.01, 0.01), 0.3, &end));
        w.levelsBar()->setActive(l1);
        QCOMPARE(w.traceSegments(l1), 0); // nothing below the lowest level
        w.setTraceMode(QString());
        QCOMPARE(w.traceSegments(l2), 0);
        QVERIFY(w.close());
    }

    // D97: Fit to walls: an object dropped by a wall stands against its face, its back to the wall.
    void objectsFitToWalls()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall); // drawn by its outside face: the body from y = 0 to 0.3
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::Object);
        auto same = [](QPointF a, QPointF b) { return std::hypot(a.x() - b.x(), a.y() - b.y()) < 1e-6; };
        QCOMPARE(w.wallTool()->snapper().walls().size(), 1);
        const kimbim::SnapWall sw = w.wallTool()->snapper().walls().first();
        const double face = sw.centre + sw.thickness / 2; // the inside face (the outside one is at y = 0)
        QVERIFY(std::abs(sw.centre - sw.thickness / 2) < 1e-9);
        auto inside = w.fitObjectToWall(QPointF(2.5, face + 0.4), 1.0, 0.6);
        QVERIFY(inside);
        QVERIFY(same(inside->origin, QPointF(3.0, face + 0.6)));
        QVERIFY(std::abs(std::abs(inside->angle) - 180.0) < 1e-6);
        auto outside = w.fitObjectToWall(QPointF(2.5, -0.4), 1.0, 0.6); // by the face at y = 0
        QVERIFY(outside);
        QVERIFY(same(outside->origin, QPointF(2.0, -0.6)));
        QVERIFY(std::abs(outside->angle) < 1e-6);
        QVERIFY(!w.fitObjectToWall(QPointF(2.5, 3.0), 1.0, 0.6)); // too far from any wall
        w.findChild<QCheckBox*>(QStringLiteral("objectFitToWalls"))->setChecked(false);
        QVERIFY(!w.fitObjectToWall(QPointF(2.5, 0.8), 1.0, 0.6));
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.close());
    }

    // D96: Archicad's 3D styles: white model and sun shadows, kept in saved views.
    void whiteModelAndShadows()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        auto* white = w.findChild<QAction*>(QStringLiteral("actionWhiteModel"));
        auto* shadows = w.findChild<QAction*>(QStringLiteral("actionShadows"));
        QVERIFY(white && shadows);
        white->setChecked(true);
        shadows->setChecked(true);
        QVERIFY(w.viewport()->whiteModel());
        QVERIFY(w.viewport()->shadows());
        auto* lines = w.findChild<QAction*>(QStringLiteral("actionLinesOnly"));
        lines->setChecked(true); // lines only wins over the white model
        QVERIFY(w.viewport()->linesOnly() && w.viewport()->whiteModel());
        lines->setChecked(false);
        white->setChecked(false);
        shadows->setChecked(false);
        QVERIFY(!w.viewport()->whiteModel() && !w.viewport()->shadows());
        QVERIFY(w.close());
    }

    // D98: Fillet/Chamfer on a slab's corners from the window.
    void filletSlabCorners()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        auto& py = kimbim::PythonEngine::instance();
        const QString floor = py.callJson("slab_types", {}, nullptr).object().value("types").toArray().first()
            .toObject().value("guid").toString();
        const QJsonObject slab = py.callJson("create_slab", {w.levelsBar()->activeStorey(), floor,
            QStringLiteral("[[0,0],[4,0],[4,4],[0,4]]"), QStringLiteral("0")}, nullptr).object();
        QVERIFY(slab.value("ok").toBool());
        w.setSelection({slab.value("guid").toString()});
        QVERIFY(w.filletSelection(0.5, QStringLiteral("chamfer")));
        QCOMPARE(py.callJson("slab_outline", {slab.value("guid").toString()}, nullptr).object()
            .value("points").toArray().size(), 8);
        QVERIFY(!w.filletSelection(0.5, QStringLiteral("nope")));
        QVERIFY(w.close());
    }

    // D98: special snap points reach the drawing tools' snappers.
    void specialSnapPointsReachTheTools()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        w.setSpecialSnapPoints(3, 0.5);
        QCOMPARE(w.wallTool()->snapper().divisions(), 3);
        QCOMPARE(w.wallTool()->snapper().specialDistance(), 0.5);
        w.setSpecialSnapPoints(2, 0.0);
        QCOMPARE(w.wallTool()->snapper().divisions(), 0);
        QVERIFY(w.close());
    }

    // D97: pick up one wall's settings and inject them into another (Archicad's eyedropper and syringe).
    void pickUpAndInject()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->finish();
        w.wallTool()->click({0, 3});
        w.wallTool()->click({5, 3});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        const QStringList walls = w.viewport()->guids();
        QCOMPARE(walls.size(), 2);
        QVERIFY(!w.injectSettings()); // nothing picked up yet
        w.setSelection({walls[0]});
        QVERIFY(w.pickUpSettings());
        w.setSelection({walls[1]});
        QVERIFY(w.injectSettings());
        QVERIFY(w.close());
    }

    // D97: a closed shape saved as a wall profile (Archicad's Profile Manager) lands in the project settings.
    void wallProfilesFromShapes()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        const QJsonObject d = kimbim::PythonEngine::instance().callJson("add_drafting",
            {w.levelsBar()->activeStorey(), QStringLiteral("rectangle"), QStringLiteral("[[0,0],[0.3,2.5]]"), QString()}, nullptr).object();
        QVERIFY(d.value("ok").toBool());
        QVERIFY(w.saveWallProfile(d.value("guid").toString(), QStringLiteral("Parapet")));
        QVERIFY(w.projectSettings().value("wall_profiles").toObject().contains(QStringLiteral("Parapet")));
        QVERIFY(!w.saveWallProfile(d.value("guid").toString(), QString()));
        QVERIFY(w.close());
    }

    // D98: Archicad's Grid System adds numbered and lettered axes at once, snappable, one undo step.
    void gridSystemAddsAxesInOneStep()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QVERIFY(w.addGridSystem(QPointF(0, 0), 0.0, QJsonArray{4, 4}, QJsonArray{3}, 1.0));
        QCOMPARE(w.wallTool()->snapper().gridLines().size(), 5);
        QVERIFY(!w.addGridSystem(QPointF(0, 0), 0.0, QJsonArray{-1}, QJsonArray{}, 1.0));
        action(w, "actionUndo")->trigger();
        QCOMPARE(w.wallTool()->snapper().gridLines().size(), 0);
        QVERIFY(w.close());
    }

    // D98: worksheets: a 2D tab of their own, listed after the levels, with no building markers.
    void worksheetsOpenAsTheirOwnTab()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        kimbim::Viewport* level = w.openPlanTab(w.levelsBar()->activeStorey());
        QVERIFY(level->markerCount() > 0); // the template's elevation markers
        QVERIFY(w.createWorksheet(QStringLiteral("Details")));
        QVERIFY(w.levelsBar()->activeIsWorksheet());
        kimbim::Viewport* sheet = w.viewport();
        QVERIFY(sheet != level && sheet->isPlanView());
        QCOMPARE(sheet->markerCount(), 0);
        QVERIFY(!w.createWorksheet(QStringLiteral("Details"))); // unique names
        QCOMPARE(w.levelsBar()->activeName(), QString("Details"));
        const QString guid = w.levelsBar()->activeStorey();
        QVERIFY(w.worksheetCommand("rename_worksheet", {guid, QStringLiteral("Window details")}));
        QCOMPARE(w.levelsBar()->activeName(), QString("Window details"));
        QVERIFY(w.worksheetCommand("delete_worksheet", {guid}));
        QVERIFY(!w.levelsBar()->activeIsWorksheet());
        QVERIFY(w.close());
    }

    // D98: a picture on a sheet (Archicad's Figure on a layout): placed, listed, removable.
    void picturesOnSheets()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        const QString number = w.addSheet(QStringLiteral("A3"), QStringLiteral("Cover"));
        QVERIFY(!number.isEmpty());
        QTemporaryDir dir;
        const QString path = dir.filePath(QStringLiteral("logo.png"));
        QImage logo(40, 20, QImage::Format_RGB32);
        logo.fill(QColor(30, 90, 160));
        QVERIFY(logo.save(path));
        QVERIFY(w.placeSheetImage(number, path));
        QVERIFY(!w.placeSheetImage(number, dir.filePath(QStringLiteral("missing.png"))));
        QVERIFY(w.createWorksheet(QStringLiteral("Renders"))); // D98: a figure on a worksheet
        QVERIFY(w.placeFigure(path, 3.0, QPointF(1, 1)));
        QVERIFY(!w.placeFigure(path, 0.0, QPointF(1, 1)));
        const QJsonObject r = kimbim::PythonEngine::instance().callJson("sheets", {}, nullptr).object();
        int images = 0;
        for (const auto& sv : r.value("sheets").toArray())
            for (const auto& sym : sv.toObject().value("symbols").toArray())
                images += sym.toObject().value("kind").toString() == QLatin1String("image");
        QCOMPARE(images, 1);
        // D98: dragging the picture's corner resizes it (proportions kept)
        kimbim::DrawingView* view = w.drawingView(QStringLiteral("sheet:") + number);
        QVERIFY(view);
        kimbim::DrawingView::Placed pic;
        for (const auto& pl : view->placed())
            if (pl.kind == QLatin1String("image"))
                pic = pl;
        QVERIFY(pic.rect.width() > 0);
        const QPointF offset = -view->toPaper(QPointF(0, 0)) * view->zoom();
        const QPointF corner = offset + pic.rect.bottomRight() * view->zoom();
        const QPointF to = offset + QPointF(pic.rect.left() + pic.rect.width() * 2, pic.rect.bottom()) * view->zoom();
        QTest::mousePress(view, Qt::LeftButton, {}, corner.toPoint());
        QMouseEvent move(QEvent::MouseMove, to, view->mapToGlobal(to), Qt::NoButton, Qt::LeftButton, Qt::NoModifier);
        QCoreApplication::sendEvent(view, &move);
        QTest::mouseRelease(view, Qt::LeftButton, {}, to.toPoint());
        double width = 0;
        for (const auto& sv : kimbim::PythonEngine::instance().callJson("sheets", {}, nullptr).object().value("sheets").toArray())
            for (const auto& sym : sv.toObject().value("symbols").toArray())
                if (sym.toObject().value("kind").toString() == QLatin1String("image"))
                    width = sym.toObject().value("w").toDouble();
        QVERIFY2(std::abs(width - pic.rect.width() * 2) < 1.0, qPrintable(QString::number(width)));
        QVERIFY(w.close());
    }

    // D71: plan tabs per level, views of the one loaded model.
    void planTabsShareTheModel()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        const QString l1 = w.levelsBar()->activeStorey();
        kimbim::Viewport* plan = w.openPlanTab(l1);
        QVERIFY(plan && plan != w.modelView());
        QCOMPARE(w.viewport(), plan);
        QVERIFY(plan->isPlanView());
        QCOMPARE(w.currentViewKey(), QStringLiteral("plan:") + l1);
        QCOMPARE(w.openPlanTab(l1), plan); // opened once, raised again
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(4, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        QCOMPARE(w.modelView()->elementCount(), plan->elementCount()); // one model
        QVERIFY(plan->elementCount() > 0);
        w.modelView()->selectGuids(plan->guids().mid(0, 1));
        QCOMPARE(plan->selectedGuids().size(), 1);
        QVERIFY(!w.modelView()->isPlanView());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        action(w, "action3DView")->trigger();
        QCOMPARE(w.viewport(), w.modelView());
        QCOMPARE(w.tool(), kimbim::MainWindow::Tool::None); // switching views cancels the tool
        action(w, "actionPlanView")->trigger(); // P: the active level's plan tab
        QCOMPARE(w.viewport(), plan);
    }

    // Imported IFCs can have storeys without a Name: the level list and the plan tabs still work
    // (they are numbered "Level 1", "Level 2" by elevation).
    void planTabForAnUnnamedLevel()
    {
        QTemporaryDir tmp;
        const QString path = tmp.filePath(QStringLiteral("sin-nombre-de-nivel.ifc"));
        auto& py = kimbim::PythonEngine::instance();
        QString error;
        QVERIFY(py.start(&error));
        QVERIFY(py.callJson("_write_test_model", {path, QStringLiteral("1")}).object().value("ok").toBool());

        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(path);
        QVERIFY(done.wait(60000));

        const QJsonArray storeys = py.callJson("storeys", {}).object().value("storeys").toArray();
        QCOMPARE(storeys.size(), 1);
        const QString level = storeys.first().toObject().value("guid").toString();
        QCOMPARE(storeys.first().toObject().value("name").toString(), QString());

        QVERIFY(w.openPlanTab(level)); // was refused when an empty Name meant "not a level"
        QVERIFY(w.viewport()->isPlanView());
        QVERIFY(w.viewport()->clipPlaneCount() >= 1); // a plan is cut
        QCOMPARE(w.viewport(), w.openPlanTab(level)); // one tab per level

        action(w, "action3DView")->trigger();
        QCOMPARE(w.viewport(), w.modelView());
        action(w, "actionPlanView")->trigger(); // P: the active (unnamed) level's plan tab
        QVERIFY(w.viewport()->isPlanView());
        QVERIFY(w.close());
    }

    // D91: a plan tab's hidden slice is the project setting, overridable per level; it has no cut slider.
    void planTabSliceAndNoCutSlider()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        action(w, "action3DView")->trigger();
        QCOMPARE(w.planCutHeight(), 1.2); // the project default
        QVERIFY2(w.currentViewShowsCutSlider(), qPrintable(w.currentViewKey())); // the 3D tab keeps the cut slider
        const QString l1 = w.levelsBar()->activeStorey();
        QVERIFY(w.setProjectSettings({{"plan_cut_levels", QJsonObject{{l1, 2.0}}}}));
        kimbim::Viewport* plan = w.openPlanTab(l1);
        QVERIFY(plan);
        QCOMPARE(w.planCutHeight(), 2.0); // the level's own slice
        QVERIFY(!w.currentViewShowsCutSlider()); // D91: a plan tab has no cut slider
        action(w, "action3DView")->trigger();
        QVERIFY(w.currentViewShowsCutSlider());
        QVERIFY(w.close());
    }

    void deletingTheActivePlanLevel()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QVERIFY(w.addLevel(QStringLiteral("Level 2"), 3.0));
        const QString l2 = w.levelsBar()->activeStorey();
        QVERIFY(w.openPlanTab(l2));
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        w.wallTool()->click(QPointF(0, 0)); // a wall half-drawn
        action(w, "actionUndo")->trigger(); // the level goes (undoing Add level)
        QVERIFY(!w.dockLayout()->view(QStringLiteral("plan:") + l2));
        QCOMPARE(w.currentViewKey(), QString("3d"));
        QCOMPARE(w.tool(), kimbim::MainWindow::Tool::None);
        QCOMPARE(w.viewport(), w.modelView());
    }

    void openingAFileClosesPlanTabs()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QVERIFY(w.openPlanTab(w.levelsBar()->activeStorey()));
        QVERIFY(w.newProject());
        for (const QString& key : w.dockLayout()->viewKeys())
            QVERIFY2(!key.startsWith(QLatin1String("plan:")), qPrintable(key));
        QCOMPARE(w.viewport(), w.modelView());
    }

    void eachViewKeepsItsOwnCut()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        kimbim::Viewport* plan = w.openPlanTab(w.levelsBar()->activeStorey());
        QVERIFY(plan->clipPlaneCount() >= 1); // a plan is cut
        QVERIFY(action(w, "actionPlanCut")->isChecked());
        w.dockLayout()->raise(QStringLiteral("3d"));
        QCOMPARE(w.modelView()->clipPlaneCount(), 0); // the 3D tab is not
        QVERIFY(!action(w, "actionPlanCut")->isChecked());
        w.dockLayout()->raise(QStringLiteral("plan:") + w.levelsBar()->activeStorey());
        QVERIFY(action(w, "actionPlanCut")->isChecked());
    }

    // D71: the tools the toolbar can show, in groups; each tool in exactly one.
    void everyToolIsInOnePaletteGroup()
    {
        kimbim::MainWindow w(nullptr, true);
        kimbim::ToolPalette* p = w.toolPalette();
        QCOMPARE(p->groups(), QStringList({"3d", "plane", "view", "edit", "mep"}));
        const QHash<QString, QStringList> expected = {
            {"3d", {"actionSelectTool", "actionWallTool", "actionSlabTool", "actionColumnTool", "actionBeamTool", "actionCurtainWallTool", "actionDoorTool",
                       "actionWindowTool", "actionStairTool", "actionRailingTool", "actionRoofTool", "actionRoomTool", "actionRoomSeparatorTool", "actionAreaTool",
                       "actionSlabOpeningTool", "actionPlaceModelTool", "actionObjectTool"}},
            {"plane", {"actionTextTool", "actionDimensionTool", "actionLeaderTool", "actionMarkTool", "actionGridTool",
                          "actionLineTool", "actionPolylineTool", "actionArcTool", "actionRectangleTool", "actionFillTool",
                          "actionTagTool", "actionAngleDimensionTool", "actionRadialDimensionTool", "actionLevelDimensionTool",
                          "actionNorthArrowTool", "actionScaleBarTool", "actionCloudTool"}},
            {"view", {"actionSectionTool", "actionElevationTool", "actionDetailTool", "actionNewPlanTab", "actionNewSheet"}},
            {"edit", {"actionMoveTool", "actionRotateTool", "actionStretchTool", "actionSplitTool", "actionTrimTool",
                         "actionJoinTool", "actionMirror", "actionCopyToLevel", "actionMeasureTool"}},
            {"mep", {"actionPlaceMepTerminal", "actionDuct", "actionPipe", "actionDrainRun", "actionFlexRun", "actionCableTray",
                        "actionSprinklerHead"}}}; // D394
        QStringList seen;
        for (const QString& g : p->groups()) {
            QStringList names;
            for (QAction* a : p->actions(g))
                names << (a ? a->objectName() : QStringLiteral("(missing)"));
            QCOMPARE(names, expected.value(g));
            seen << names;
        }
        QCOMPARE(QSet<QString>(seen.begin(), seen.end()).size(), seen.size()); // each in one group only
        QVERIFY(!w.findChild<QToolBar*>(QStringLiteral("modelingToolbar"))); // the old toolbar is gone
        QVERIFY(w.dockLayout()->manager()->findDockWidget("tools"));
        action(w, "actionMirror")->trigger();
        QCOMPARE(w.tool(), kimbim::MainWindow::Tool::None); // nothing selected: refused, as before
    }

    // D407: the default tools in one column of icons on the left; D90: icon panel tabs; the rarely used
    // panels in View > Panels (and the panel area's Panels button).
    void toolbarAndPanelTabs()
    {
        kimbim::MainWindow w(nullptr, true);
        w.resize(1500, 860);
        w.show();
        QVERIFY(w.newProject());
        QCoreApplication::processEvents();
        kimbim::ToolPalette* p = w.toolPalette();
        for (const QString& g : p->groups())
            for (QAction* a : p->actions(g))
                QVERIFY2(!a->icon().isNull(), qPrintable(a->objectName()));
        QCOMPARE(p->tools(), kimbim::Preferences::defaultToolbar());
        QCOMPARE(p->buttons().size(), p->tools().size()); // each default is a real tool
        QCOMPARE(p->columns(), 1);
        QVERIFY2(p->findChild<QScrollArea*>()->widget()->sizeHint().height() <= 700,
            qPrintable(QString::number(p->findChild<QScrollArea*>()->widget()->sizeHint().height())));
        p->buttonFor(action(w, "actionWallTool"))->click();
        QCOMPARE(w.tool(), kimbim::MainWindow::Tool::Wall);
        p->buttonFor(action(w, "actionSelectTool"))->click();
        QCOMPARE(w.tool(), kimbim::MainWindow::Tool::None);
        p->setTools({"actionDuct", "actionSelectTool"}); // kept as the user's preference
        QCOMPARE(w.preferences().toolbarTools(), QStringList({"actionDuct", "actionSelectTool"}));
        QVERIFY(p->buttonFor(action(w, "actionDuct")));

        ads::CDockWidget* tree = w.dockLayout()->manager()->findDockWidget("tree");
        QVERIFY(!tree->icon().isNull());
        auto* panelsButton = tree->dockAreaWidget()->titleBar()->findChild<QToolButton*>(QStringLiteral("panelsButton"));
        QVERIFY(panelsButton && panelsButton->isVisibleTo(w.dockLayout()->manager()));
        QMenu* panels = w.findChild<QMenu*>(QStringLiteral("panelsMenu"));
        QCOMPARE(panelsButton->menu(), panels);
        for (const char* name : {"actionFindSelect", "actionCheckModel", "actionObjectLibrary", "actionSchedules", "actionConsole"})
            QVERIFY2(panels->actions().contains(action(w, name)), name);
        QVERIFY(!w.dockLayout()->manager()->findDockWidget("findselect")); // no tab until opened
        action(w, "actionFindSelect")->trigger();
        QVERIFY(w.dockLayout()->isPanelShown(QStringLiteral("findselect")));
        QCOMPARE(w.dockLayout()->manager()->findDockWidget("findselect")->dockAreaWidget(), tree->dockAreaWidget());
        // The toolbar has a grip to drag it by; floated, it comes back from its menu.
        ads::CDockWidget* tools = w.dockLayout()->manager()->findDockWidget("tools");
        QVERIFY(tools->dockAreaWidget()->titleBar()->isVisible());
        QVERIFY2(tools->dockAreaWidget()->width() <= 60, qPrintable(QString::number(tools->dockAreaWidget()->width())));
        action(w, "actionFloatTools")->trigger();
        QVERIFY(tools->isFloating());
        action(w, "actionDockTools")->trigger();
        QVERIFY(!tools->isFloating());
        QCoreApplication::processEvents();
        QVERIFY2(tools->dockAreaWidget()->width() <= 60, qPrintable(QString::number(tools->dockAreaWidget()->width())));
    }

    void aWindowLargerThanTheScreenIsClamped()
    {
#ifdef Q_OS_MACOS
        QSKIP("the offscreen macOS screen and the window manager disagree about the available area");
#endif
        kimbim::MainWindow w(nullptr, true);
        QScreen* screen = w.screen();
        QVERIFY(screen);
        const QRect avail = screen->availableGeometry();
        w.setWindowState(w.windowState() & ~Qt::WindowMaximized);
        w.resize(avail.width() + 400, avail.height() + 300);
        w.show();
        QApplication::processEvents();
        // The offscreen test screen can be smaller than the window's layout minimum: the clamp must
        // shrink it as far as the minimum allows, and never leave it off the top-left of the screen.
        QVERIFY2(w.width() <= std::max(avail.width(), w.minimumWidth()),
            qPrintable(QStringLiteral("%1 > %2").arg(w.width()).arg(std::max(avail.width(), w.minimumWidth()))));
        QVERIFY2(w.height() <= std::max(avail.height(), w.minimumHeight()),
            qPrintable(QStringLiteral("%1 > %2").arg(w.height()).arg(std::max(avail.height(), w.minimumHeight()))));
        QVERIFY(w.geometry().left() >= avail.left());
        QVERIFY(w.geometry().top() >= avail.top());
        if (w.height() <= avail.height())
            QVERIFY(w.geometry().bottom() <= avail.bottom());
    }

    void sheetSettingsAndPlaceDrawingDialogs()
    {
        const QJsonObject sheet{{QStringLiteral("number"), QStringLiteral("A01")},
            {QStringLiteral("title"), QStringLiteral("Plans")},
            {QStringLiteral("paper"), QStringLiteral("A1")},
            {QStringLiteral("background"), QStringLiteral("#ffffff")},
            {QStringLiteral("views"), QJsonArray{QJsonObject{{QStringLiteral("drawing"), QStringLiteral("g1")},
                                                           {QStringLiteral("name"), QStringLiteral("Plan")},
                                                           {QStringLiteral("scale"), 100},
                                                           {QStringLiteral("x"), 10},
                                                           {QStringLiteral("y"), 20}}}}};
        kimbim::SheetSettingsDialog settings(sheet);
        QJsonObject changes = settings.changes();
        QCOMPARE(changes.value(QStringLiteral("title")).toString(), QStringLiteral("Plans"));
        QCOMPARE(changes.value(QStringLiteral("number")).toString(), QStringLiteral("A01"));
        QCOMPARE(changes.value(QStringLiteral("paper")).toString(), QStringLiteral("A1"));
        QCOMPARE(changes.value(QStringLiteral("background")).toString(), QStringLiteral("#ffffff"));
        auto* table = settings.placedTable();
        QCOMPARE(table->rowCount(), 1);
        auto* spin = qobject_cast<QSpinBox*>(table->cellWidget(0, 1));
        QVERIFY(spin);
        spin->setValue(50);
        changes = settings.changes();
        QCOMPARE(changes.value(QStringLiteral("placements")).toObject().value(QStringLiteral("g1"))
                     .toObject().value(QStringLiteral("scale")).toInt(), 50);
        table->item(0, 2)->setCheckState(Qt::Checked);
        changes = settings.changes();
        QCOMPARE(changes.value(QStringLiteral("removed")).toArray().size(), 1);

        const QJsonArray drawings{QJsonObject{{QStringLiteral("guid"), QStringLiteral("g1")},
                                          {QStringLiteral("name"), QStringLiteral("Plan")},
                                          {QStringLiteral("kind"), QStringLiteral("plan")}},
            QJsonObject{{QStringLiteral("guid"), QStringLiteral("g2")},
                {QStringLiteral("name"), QStringLiteral("Section")},
                {QStringLiteral("kind"), QStringLiteral("section")}}};
        kimbim::PlaceDrawingDialog place(drawings, {QStringLiteral("g1")}, QStringLiteral("g1"), 100);
        QCOMPARE(place.drawing(), QStringLiteral("g2")); // g1 is already on the sheet
        QCOMPARE(place.scale(), 100);
        place.findChild<QSpinBox*>(QStringLiteral("placeDrawingScale"))->setValue(50);
        QCOMPARE(place.scale(), 50);

        kimbim::PlacedDrawingDialog placed(QStringLiteral("Plan"), 100, 10, 20);
        QCOMPARE(placed.title(), QStringLiteral("Plan"));
        QCOMPARE(placed.scale(), 100);
        QCOMPARE(placed.x(), 10.0);
        QCOMPARE(placed.y(), 20.0);
    }

    void newPlanTabAndNewSheetFromThePalette()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        action(w, "actionNewPlanTab")->trigger();
        QCOMPARE(w.currentViewKey(), QStringLiteral("plan:") + w.levelsBar()->activeStorey());
        const int sheets = w.sheetsPanel()->count();
        action(w, "actionNewSheet")->trigger();
        QCOMPARE(w.sheetsPanel()->count(), sheets + 1);
    }

    // D71: the active tool's fields in a strip above the active view, only while a tool is active.
    void toolOptionsFollowTheTool()
    {
        kimbim::MainWindow w(nullptr, true);
        w.show();
        QVERIFY(w.newProject());
        kimbim::ToolOptionsBar* bar = w.toolOptions();
        QVERIFY(bar->isHidden());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        QVERIFY(!bar->isHidden());
        QVERIFY(w.findChild<QDoubleSpinBox*>(QStringLiteral("wallHeight"))->isVisibleTo(bar));
        QVERIFY(!w.findChild<QComboBox*>(QStringLiteral("roofKind"))->isVisibleTo(bar));
        QVERIFY(!w.findChild<QComboBox*>(QStringLiteral("sectionShape"))->isVisibleTo(bar));
        w.setTool(kimbim::MainWindow::Tool::Roof);
        QVERIFY(w.findChild<QComboBox*>(QStringLiteral("roofKind"))->isVisibleTo(bar));
        w.setTool(kimbim::MainWindow::Tool::Section);
        QVERIFY(w.findChild<QComboBox*>(QStringLiteral("sectionShape"))->isVisibleTo(bar));
        QVERIFY(w.findChild<QComboBox*>(QStringLiteral("drawingDepthMode"))->isVisibleTo(bar)); // D173
        w.setTool(kimbim::MainWindow::Tool::Slab); // D168: slope and edge fields
        QVERIFY(w.findChild<QDoubleSpinBox*>(QStringLiteral("slabSlopeX"))->isVisibleTo(bar));
        QVERIFY(w.findChild<QDoubleSpinBox*>(QStringLiteral("slabSlopeY"))->isVisibleTo(bar));
        QVERIFY(w.findChild<QCheckBox*>(QStringLiteral("slabEdge"))->isVisibleTo(bar));
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(bar->isHidden());
        QVERIFY(w.dockLayout()->view(w.currentViewKey())->isAncestorOf(bar)); // in the active tab
        QVERIFY(w.openPlanTab(w.levelsBar()->activeStorey()));
        QVERIFY(w.dockLayout()->view(w.currentViewKey())->isAncestorOf(bar)); // it moves with the active view
        QVERIFY(!w.findChild<QToolBar*>(QStringLiteral("toolFieldsToolbar")));
    }

    // D71: the bottom bar: pen, layers, zoom, selection, messages.
    void bottomBarFollowsTheWindow()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        QCOMPARE(w.statusStrip()->message(), QCoreApplication::translate("kimbim::MainWindow", "Wall: click the start point"));
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(4, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.statusStrip()->selectionText().isEmpty());
        w.setSelection(w.viewport()->guids().mid(0, 1));
        QCOMPARE(w.statusStrip()->selectionText(), QStringLiteral("1 ") + kimbim::ModelTreePanel::plainName(QStringLiteral("IfcWall")));
        QVERIFY(!w.statusStrip()->layersText().isEmpty());
        QVERIFY(w.statusBar()->isHidden());
    }

    // D75: one row of chrome: the title bar holds the menus, the level and cuts, the title and the
    // Versions button; no top toolbar and no separate menu row.
    void oneTitleBar()
    {
#ifdef Q_OS_MACOS
        QSKIP("the custom frameless title bar is Windows/Linux only (TitleBar::install)");
#endif
        kimbim::MainWindow w(nullptr, true);
        for (QToolBar* b : w.findChildren<QToolBar*>())
            if (b->objectName() != QLatin1String("proposalToolbar")) // D111: the proposal bar is a top toolbar
                QVERIFY(w.toolBarArea(b) != Qt::TopToolBarArea);
        kimbim::TitleBar* bar = w.titleBar();
        QCOMPARE(w.menuWidget(), static_cast<QWidget*>(bar));
        QVERIFY(w.windowFlags() & Qt::FramelessWindowHint);
        QVERIFY(bar->findChild<kimbim::LevelsBar*>());
        QVERIFY(bar->findChild<QDoubleSpinBox*>(QStringLiteral("planCutHeight")));
        QVERIFY(bar->findChild<QToolButton*>(QStringLiteral("versionsButton")));
        for (const char* name : {"minimizeButton", "maximizeButton", "closeButton"})
            QVERIFY(bar->findChild<QAbstractButton*>(QLatin1String(name)));
        QStringList menus;
        for (QAction* a : bar->menuBar()->actions())
            menus << a->text().remove(QLatin1Char('&'));
        QCOMPARE(menus, QStringList({"File", "Edit", "View", "Model", "Engineering", "Graphics", "Versions", "Help"}));
        // Add level and New model are in the level drop-down and the Model menu, not buttons.
        QVERIFY(!bar->findChild<QToolButton*>(QStringLiteral("addLevel")));
        QVERIFY(action(w, "actionAddLevel") && action(w, "actionNewModel"));
    }

    // D75: a narrow window collapses the menus into one menu button instead of clipping them.
    void narrowTitleBarCollapsesTheMenus()
    {
        kimbim::MainWindow w(nullptr, true);
        if (w.screen()->availableGeometry().width() < 1600)
            QSKIP("the offscreen screen is narrower than the window this test needs");
        w.resize(1600, 900);
        w.show();
        QVERIFY(QTest::qWaitForWindowExposed(&w));
        kimbim::TitleBar* bar = w.titleBar();
        QVERIFY(!bar->menusCollapsed());
        QVERIFY(bar->menuButton()->isHidden());
        w.resize(700, 900);
        QTRY_VERIFY(bar->menusCollapsed());
        QVERIFY(!bar->menuButton()->isHidden());
        bar->menuButton()->menu()->popup(QPoint()); // filled when shown: the same menus
        QCOMPARE(bar->menuButton()->menu()->actions().size(), bar->menuBar()->actions().size());
        bar->menuButton()->menu()->close();
        w.resize(1600, 900);
        QTRY_VERIFY(!bar->menusCollapsed());
    }

    // D75: the title shows the document, its design option and a modified marker; empty space drags.
    void titleBarShowsTheDocument()
    {
        kimbim::MainWindow w(nullptr, true);
        w.resize(1600, 900);
        w.show();
        QVERIFY(QTest::qWaitForWindowExposed(&w));
        QVERIFY(w.newProject());
        kimbim::TitleBar* bar = w.titleBar();
        QVERIFY(bar->title().contains(QObject::tr("Untitled")));
        QVERIFY(!bar->title().startsWith(QStringLiteral("NicBim")));
        QVERIFY(w.addLevel(QStringLiteral("Level 2"), 3.0));
        QVERIFY(bar->title().endsWith(QStringLiteral("•")));
        QWidget* title = bar->findChild<QWidget*>(QStringLiteral("documentTitle"));
        QVERIFY(bar->isDragArea(title->geometry().center()));
        QWidget* versions = bar->findChild<QWidget*>(QStringLiteral("versionsButton"));
        QVERIFY(!bar->isDragArea(versions->geometry().center()));
    }

    // A maximized window's content keeps out of the frame's overhang, and only that: a minimized one
    // (Windows puts it at -32000, -32000) took the 25600 px "overhang" as margins, the layout made them
    // the window's minimum and the window grew to 32800 x 32164 pixels and crashed (createDIB failed).
    void maximizedMarginsAreOnlyTheFrame()
    {
        const QRect work(0, 0, 1920, 1020); // 1920 x 1080 at 125 %, the taskbar below
        // maximized: the frame (10 px at 120 dpi) reaches past every side
        QCOMPARE(kimbim::TitleBar::maximizedMargins(work.adjusted(-10, -10, 10, 10), work, 10, 1.25), QMargins(8, 8, 8, 8));
        QCOMPARE(kimbim::TitleBar::maximizedMargins(work, work, 10, 1.25), QMargins());
        // minimized: the iconic rect, nowhere near the work area
        const QRect iconic(-32000, -32000, 200, 40);
        QCOMPARE(kimbim::TitleBar::maximizedMargins(iconic, work, 10, 1.25), QMargins());
        // a window larger than the screen (growing), or across monitors: never more than a frame
        const QMargins grown = kimbim::TitleBar::maximizedMargins(QRect(-7, -7, 32800, 32164), work, 10, 1.25);
        QVERIFY(grown.left() <= 16 && grown.top() <= 16 && grown.right() <= 16 && grown.bottom() <= 16);
        QCOMPARE(kimbim::TitleBar::maximizedMargins(QRect(-1930, -10, 1940, 1040), work, 10, 1.25), QMargins(0, 8, 0, 8));
    }

    // D71: double-click an element for its properties; a level for its plan.
    void doubleClickShowsPropertiesOrOpensThePlan()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(4, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        const QString wall = w.viewport()->guids().constLast();
        w.dockLayout()->raisePanel(QStringLiteral("tree"));
        QVERIFY(!w.dockLayout()->isPanelShown(QStringLiteral("properties")));
        emit w.viewport()->elementDoubleClicked(wall);
        QVERIFY(w.dockLayout()->isPanelShown(QStringLiteral("properties")));
        QCOMPARE(w.selection(), QStringList({wall}));
        emit w.treePanel()->guidActivated(w.levelsBar()->activeStorey()); // a level opens its plan
        QCOMPARE(w.currentViewKey(), QStringLiteral("plan:") + w.levelsBar()->activeStorey());
    }

    void visibilityActionsUseTheSelection()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        kimbim::Viewport* v = w.viewport();
        v->addBatch(batch(4));

        v->selectGuids({"g1"});
        action(w, "actionHideSelected")->trigger();
        QCOMPARE(v->visibleElementCount(), 3);

        v->selectGuids({"g0", "g2"});
        action(w, "actionIsolateSelected")->trigger();
        QCOMPARE(v->visibleElementCount(), 2);

        action(w, "actionShowAll")->trigger();
        QCOMPARE(v->visibleElementCount(), 4);
    }

    void cutActionsAddAndRemoveClipPlanes()
    {
        kimbim::MainWindow w(nullptr, true);
        kimbim::Viewport* v = w.viewport();
        v->addBatch(batch(4));
        QCOMPARE(v->clipPlaneCount(), 0);
        w.setPlanCutHeight(0.5);
        action(w, "actionPlanCut")->setChecked(true);
        QCOMPARE(v->clipPlaneCount(), 1);
        action(w, "actionSectionBox")->setChecked(true); // nothing selected: box around the visible model
        QCOMPARE(v->clipPlaneCount(), 7);
        action(w, "actionPlanCut")->setChecked(false);
        QCOMPARE(v->clipPlaneCount(), 6);
        action(w, "actionSectionBox")->setChecked(false);
        QCOMPARE(v->clipPlaneCount(), 0);
    }

    // M2: bulk edit, undo/redo, save, unsaved-changes state (real engine, fixture model).
    void editUndoRedoSave()
    {
        QTemporaryDir tmp;
        const QString path = tmp.filePath(QStringLiteral("modelo ñ.ifc"));
        auto& py = kimbim::PythonEngine::instance();
        QString error;
        QVERIFY(py.start(&error));
        py.callJson("_write_test_model", {path});

        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(path);
        QVERIFY(done.wait(60000));
        const QStringList walls = w.viewport()->guids();
        QCOMPARE(walls.size(), 2);
        w.setSelection(walls);
        QVERIFY(!w.isDirty());

        auto fire = [&] {
            const QJsonObject m = py.callJson("properties_multi",
                {QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(walls)).toJson(QJsonDocument::Compact))}).object();
            return m["psets"].toObject()["Pset_WallCommon"].toObject()["FireRating"].toObject()["value"].toString();
        };
        QVERIFY(w.applyPropertyEdit("Pset_WallCommon", "FireRating", QJsonValue("EI90")));
        QCOMPARE(fire(), QString("EI90"));
        QVERIFY(w.isDirty());
        QVERIFY(w.windowTitle().contains("[*]") && w.isWindowModified());

        action(w, "actionUndo")->trigger();
        QCOMPARE(fire(), QString("EI30"));
        QVERIFY(!w.isDirty());
        action(w, "actionRedo")->trigger();
        QCOMPARE(fire(), QString("EI90"));

        const QString out = tmp.filePath(QStringLiteral("salida.ifc"));
        QVERIFY(w.saveAs(out));
        QVERIFY(!w.isDirty());
        QFile f(out);
        QVERIFY(f.open(QIODevice::ReadOnly));
        QVERIFY(f.readAll().contains("EI90"));

        QVERIFY(!w.applyPropertyEdit("Pset_WallCommon", "IsExternal", QJsonValue("maybe"))); // invalid boolean
        QVERIFY(!w.isDirty());

        QVERIFY(w.applyPropertyEdit("Pset_WallCommon", "FireRating", QJsonValue("EI120")));
        QVERIFY(w.isDirty());
        QVERIFY(w.close()); // quiet mode: never a modal dialog
    }

    // D50: a type edit reaches every element of the type (one undo step); reset brings the type value back.
    void typeEditAndResetToType()
    {
        QTemporaryDir tmp;
        const QString path = tmp.filePath(QStringLiteral("tipos.ifc"));
        auto& py = kimbim::PythonEngine::instance();
        QString error;
        QVERIFY(py.start(&error));
        py.callJson("_write_test_model", {path});

        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(path);
        QVERIFY(done.wait(60000));
        const QStringList walls = w.viewport()->guids();
        QCOMPARE(walls.size(), 2);

        auto u = [&](const QString& guid) {
            const QJsonObject m = py.callJson("properties_multi",
                {QString::fromUtf8(QJsonDocument(QJsonArray{guid}).toJson(QJsonDocument::Compact))}).object();
            return m["psets"].toObject()["Pset_WallCommon"].toObject()["ThermalTransmittance"].toObject();
        };
        w.setSelection({walls[0]});
        QVERIFY(w.applyTypeEdit("Pset_WallCommon", "ThermalTransmittance", QJsonValue(0.5)));
        QCOMPARE(u(walls[1])["value"].toDouble(), 0.5); // not selected, same type
        QVERIFY(w.isDirty());
        action(w, "actionUndo")->trigger();
        QCOMPARE(u(walls[1])["value"].toDouble(), 0.35);
        QVERIFY(!w.isDirty());

        QVERIFY(w.applyPropertyEdit("Pset_WallCommon", "ThermalTransmittance", QJsonValue(0.9)));
        QCOMPARE(u(walls[0])["source"].toString(), QString("override"));
        QVERIFY(w.resetToType("Pset_WallCommon", "ThermalTransmittance"));
        QCOMPARE(u(walls[0])["source"].toString(), QString("type"));
        QCOMPARE(u(walls[0])["value"].toDouble(), 0.35);
        QVERIFY(w.close());
    }

    // Slice 4: Delete removes the selection from the model, the view and the tree; undo brings it back.
    void deleteAndUndoUpdateViewAndTree()
    {
        QTemporaryDir tmp;
        const QString path = tmp.filePath(QStringLiteral("borrar.ifc"));
        auto& py = kimbim::PythonEngine::instance();
        QString error;
        QVERIFY(py.start(&error));
        py.callJson("_write_test_model", {path});

        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(path);
        QVERIFY(done.wait(60000));
        const QStringList walls = w.viewport()->guids();
        QCOMPARE(walls.size(), 2);
        w.viewport()->selectGuids({walls[0]});
        w.setSelection({walls[0]});
        action(w, "actionDelete")->trigger();
        QCOMPARE(w.viewport()->elementCount(), 1);
        QVERIFY(!w.viewport()->guids().contains(walls[0]));
        QVERIFY(!w.treeHasGuid(walls[0]));
        QVERIFY(w.selection().isEmpty());
        QVERIFY(w.isDirty());
        action(w, "actionUndo")->trigger();
        QCOMPARE(w.viewport()->elementCount(), 2);
        QVERIFY(w.viewport()->guids().contains(walls[0]));
        QVERIFY(w.treeHasGuid(walls[0]));
        QVERIFY(w.close());
    }

    // Slice 4: new project with one level; levels can be added and undone.
    void newProjectAndLevels()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QCOMPARE(w.viewport()->elementCount(), 0);
        QCOMPARE(w.levelsBar()->count(), 1);
        QVERIFY(!w.isDirty());
        QVERIFY(w.windowTitle().contains(QObject::tr("Untitled")));
        QVERIFY(w.addLevel(QStringLiteral("Level 2"), 3.0));
        QCOMPARE(w.levelsBar()->count(), 2);
        QCOMPARE(w.levelsBar()->activeElevation(), 3.0);
        QVERIFY(w.isDirty());
        action(w, "actionUndo")->trigger();
        QCOMPARE(w.levelsBar()->count(), 1);
        QCOMPARE(w.levelsBar()->activeElevation(), 0.0);
        action(w, "actionPlanView")->trigger();
        QVERIFY(w.viewport()->isPlanView());
        action(w, "action3DView")->trigger();
        QVERIFY(!w.viewport()->isPlanView());
        QVERIFY(w.close());
    }

    // Slice 5: the real tools end to end: walls, a door (undo removes it and closes the hole),
    // a slab from the wall loop, and Esc leaving the tool.
    void wallsDoorSlabWithTheTools()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(8, 0), QPointF(8, 6), QPointF(0, 6), QPointF(0, 0)})
            w.wallTool()->click(p);
        QCOMPARE(w.viewport()->elementCount(), 4);
        const QStringList walls = w.viewport()->guids();

        w.setTool(kimbim::MainWindow::Tool::Door);
        QVERIFY(action(w, "actionDoorTool")->isChecked());
        QVERIFY(!action(w, "actionWallTool")->isChecked());
        w.hostTool()->setTolerance(0.05);
        w.hostTool()->click(QPointF(4.0, 0.02));
        QCOMPARE(w.viewport()->elementCount(), 5);
        action(w, "actionUndo")->trigger();
        QCOMPARE(w.viewport()->elementCount(), 4);
        action(w, "actionRedo")->trigger();
        QCOMPARE(w.viewport()->elementCount(), 5);

        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.slabFromWalls(walls));
        QCOMPARE(w.viewport()->elementCount(), 6);
        QVERIFY(!w.slabFromWalls(walls.mid(0, 2))); // not a closed loop: refused, nothing added
        QCOMPARE(w.viewport()->elementCount(), 6);

        w.setTool(kimbim::MainWindow::Tool::Slab);
        w.polygonTool()->click({10, 0});
        w.polygonTool()->click({12, 0});
        w.polygonTool()->click({12, 2});
        w.polygonTool()->finish(); // Enter
        QCOMPARE(w.viewport()->elementCount(), 7);
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(!w.viewport()->isDrawingMode());
        QVERIFY(w.close());
    }

    // Slice 6: columns, beams and grid lines through the tools; undo removes them.
    void columnBeamGridWithTheTools()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Grid);
        w.twoPointTool()->click({0, -1});
        w.twoPointTool()->click({0, 7});
        QCOMPARE(w.gridLineCount(), 1);
        w.setTool(kimbim::MainWindow::Tool::Column);
        w.columnAt(QPointF(0.03, 0.02)); // snaps onto the grid line
        QCOMPARE(w.viewport()->elementCount(), 1);
        w.setTool(kimbim::MainWindow::Tool::Beam);
        w.twoPointTool()->click({0, 0});
        w.twoPointTool()->click({0, 5});
        QCOMPARE(w.viewport()->elementCount(), 2);
        action(w, "actionUndo")->trigger();
        QCOMPARE(w.viewport()->elementCount(), 1);
        action(w, "actionUndo")->trigger();
        action(w, "actionUndo")->trigger();
        QCOMPARE(w.viewport()->elementCount(), 0);
        QCOMPARE(w.gridLineCount(), 0);
        QVERIFY(w.close());
    }

    // Slice 6: editing through the tools: move a wall (its door follows), slide a door, rotate a
    // beam, stretch a wall, change a wall's height, resize a door; undo restores.
    void moveRotateStretchWithTheTools()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(8, 0), QPointF(8, 6), QPointF(0, 6), QPointF(0, 0)})
            w.wallTool()->click(p);
        const QStringList walls = w.viewport()->guids();
        w.setTool(kimbim::MainWindow::Tool::Door);
        w.hostTool()->setTolerance(0.05);
        w.hostTool()->click({4.0, 0.0});
        QString door;
        for (const QString& g : w.viewport()->guids())
            if (w.viewport()->typeOf(g) == QLatin1String("IfcDoor"))
                door = g;
        QVERIFY(!door.isEmpty());
        auto centre = [&](const QString& g) {
            double x0, y0, z0, x1, y1, z1;
            w.viewport()->boundsOf({g}).Get(x0, y0, z0, x1, y1, z1);
            return QVector<double>{(x0 + x1) / 2, (y0 + y1) / 2, z1, x1 - x0, y1 - y0};
        };
        const double doorY = centre(door)[1];
        // Batches are re-made as walls get joined, so find the south wall by where it is.
        QString south;
        for (const QString& g : walls)
            if (std::abs(centre(g)[1]) < 0.2 && centre(g)[3] > 7.0)
                south = g;
        QVERIFY(!south.isEmpty());

        // Move the south wall 1 m south: the door goes with it, the side walls follow.
        w.setSelection({south});
        w.setTool(kimbim::MainWindow::Tool::Move);
        w.twoPointTool()->click({4, 0});
        w.twoPointTool()->click({4, -1});
        QVERIFY(std::abs(centre(door)[1] - (doorY - 1.0)) < 0.01);
        action(w, "actionUndo")->trigger();
        QVERIFY(std::abs(centre(door)[1] - doorY) < 0.01);

        // Moving only the door slides it along its wall.
        w.setSelection({door});
        w.setTool(kimbim::MainWindow::Tool::Move);
        w.twoPointTool()->setOrtho(true); // Shift: straight along X
        w.twoPointTool()->click({4, 0});
        w.twoPointTool()->click({6, 0.5});
        w.twoPointTool()->setOrtho(false);
        QVERIFY(std::abs(centre(door)[0] - 6.0) < 0.01);
        QVERIFY(std::abs(centre(door)[1] - doorY) < 0.01);

        // Rotate a beam 90 degrees around its start.
        w.setTool(kimbim::MainWindow::Tool::Beam);
        w.twoPointTool()->click({10, 0});
        w.twoPointTool()->click({14, 0});
        const QString beam = w.viewport()->guids().last();
        w.setSelection({beam});
        w.setTool(kimbim::MainWindow::Tool::Rotate);
        w.rotateTool()->click({10, 0});
        w.rotateTool()->click({14, 0});
        w.rotateTool()->click({10, 4});
        QVERIFY(std::abs(centre(beam)[4] - 4.0) < 0.01); // now 4 m along Y
        QVERIFY(w.viewport()->guids().contains(beam));   // same element

        // Stretch a free wall's end from x = 24 to x = 26.
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({20, 0});
        w.wallTool()->click({24, 0});
        w.wallTool()->finish();
        const QString free = w.viewport()->guids().last();
        w.setTool(kimbim::MainWindow::Tool::Stretch);
        w.gripTool()->setTolerance(0.1);
        w.gripTool()->click({24, 0});
        w.gripTool()->click({26, 0});
        QVERIFY(std::abs(centre(free)[3] - 6.0) < 0.05);

        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.setWallHeight({free}, 4.5));
        QVERIFY(std::abs(centre(free)[2] - 4.5) < 0.01);
        QVERIFY(w.resizeOpening(door, 1.2, 2.2, 0.0));
        QVERIFY(std::abs(centre(door)[3] - 1.25) < 0.01);
        QVERIFY(!w.resizeOpening(door, 9.0, 2.2, 0.0)); // too wide: refused
        QVERIFY(w.close());
    }

    // Slice 7: a second floor: copy the walls (with their door) up, a stair to the next level, and a
    // stair hole in the upper floor slab.
    void splitTrimAndJoinWithTheTools()
    {
        // D80: split a wall with a door, merge it back, trim a crossing wall, join and unjoin; undo.
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({10, 0});
        w.wallTool()->finish();
        const QString wall = w.viewport()->guids().last();
        w.setTool(kimbim::MainWindow::Tool::Door);
        w.hostTool()->setTolerance(0.05);
        w.hostTool()->click({2.0, 0.0});
        auto walls = [&] {
            QStringList out;
            for (const QString& g : w.viewport()->guids())
                if (w.viewport()->typeOf(g).startsWith(QLatin1String("IfcWall")))
                    out << g;
            return out;
        };
        auto lengthX = [&](const QString& g) {
            double x0, y0, z0, x1, y1, z1;
            w.viewport()->boundsOf({g}).Get(x0, y0, z0, x1, y1, z1);
            return x1 - x0;
        };
        QCOMPARE(walls().size(), 1);

        w.setTool(kimbim::MainWindow::Tool::Split);
        QVERIFY(w.toolOptions()->findChild<QComboBox*>("modifyMode")->isHidden());
        w.modifyTool()->setTolerance(0.05);
        w.modifyTool()->click({6.0, 0.05});
        QCOMPARE(walls().size(), 2);
        QVERIFY(std::abs(lengthX(wall) - 6.0) < 0.2); // the original keeps the start (and the door)
        QString piece;
        for (const QString& g : walls())
            if (g != wall)
                piece = g;
        QVERIFY(std::abs(lengthX(piece) - 4.0) < 0.2);
        action(w, "actionUndo")->trigger();
        QCOMPARE(walls().size(), 1);
        action(w, "actionRedo")->trigger();
        QCOMPARE(walls().size(), 2);

        // Join merges the two pieces back into the first.
        w.setTool(kimbim::MainWindow::Tool::Join);
        w.modifyTool()->setTolerance(0.05);
        w.modifyTool()->click({1.0, 0.0});
        w.modifyTool()->click({9.0, 0.0});
        QCOMPARE(walls(), QStringList{wall});
        QVERIFY(std::abs(lengthX(wall) - 10.0) < 0.4);

        // A crossing wall trimmed to it, keeping the north side.
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({5, -2});
        w.wallTool()->click({5, 4});
        w.wallTool()->finish();
        const QString cross = w.viewport()->guids().last();
        w.setTool(kimbim::MainWindow::Tool::Trim);
        auto* mode = w.toolOptions()->findChild<QComboBox*>("modifyMode");
        QCOMPARE(mode->count(), 2);
        w.modifyTool()->setTolerance(0.05);
        w.modifyTool()->click({3.0, 0.0}); // the boundary
        w.modifyTool()->click({5.0, 3.0}); // the wall to trim, on the side to keep
        double x0, y0, z0, x1, y1, z1;
        w.viewport()->boundsOf({cross}).Get(x0, y0, z0, x1, y1, z1);
        QVERIFY(y0 > -0.5 && y1 > 3.9);

        // Unjoin (the Join tool's second mode) breaks the T the trim made.
        w.setTool(kimbim::MainWindow::Tool::Join);
        w.toolOptions()->findChild<QComboBox*>("modifyMode")->setCurrentIndex(1);
        QCOMPARE(w.modifyTool()->mode(), kimbim::ModifyTool::Mode::Unjoin);
        w.modifyTool()->click({5.0, 3.0});
        w.modifyTool()->click({3.0, 0.0});
        QVERIFY(!w.unjoinElements(cross, wall)); // no longer joined: refused
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.close());
    }

    void lStairRailingAndRampWithTheTools()
    {
        // D88: an L stair drawn with the Stair tool, railings on it with the Railing tool, a ramp.
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString l1 = w.levelsBar()->activeStorey();
        QVERIFY(w.addLevel(QStringLiteral("Level 2"), 3.0));
        w.levelsBar()->setActive(l1);
        QVERIFY(w.openPlanTab(l1)); // the plan symbol shows in plan views
        w.setTool(kimbim::MainWindow::Tool::Stair);
        w.setStairShape(QStringLiteral("stair"), QStringLiteral("L"), QStringLiteral("left"));
        w.twoPointTool()->click({1, 1});
        w.twoPointTool()->click({5, 1});
        QCOMPARE(w.viewport()->elementCount(), 3); // two flights and a landing
        QStringList flights;
        for (const QString& g : w.viewport()->guids())
            if (w.viewport()->typeOf(g) == QLatin1String("IfcStairFlight"))
                flights << g;
        QCOMPARE(flights.size(), 2);
        double x0, y0, z0, x1, y1, z1;
        w.viewport()->boundsOf(w.viewport()->guids()).Get(x0, y0, z0, x1, y1, z1);
        QVERIFY(std::abs(z1 - 3.0) < 0.01);                 // up to Level 2
        QVERIFY(std::abs(x1 - (1.0 + 8 * 0.28 + 1.0)) < 0.01); // the quarter landing's far side
        QVERIFY(y1 > 1.0 + 0.5 + 8 * 0.28 - 0.01);            // the second flight turns left
        // A click on a flight selects the stair with its parts; Properties show the stair.
        w.setTool(kimbim::MainWindow::Tool::None);
        w.setSelection({flights.first()});
        QCOMPARE(w.selection().size(), 4); // the stair, two flights, the landing
        // The plan symbol is drawn as plan annotations named after the stair.
        bool symbol = false;
        for (const QString& g : w.viewport()->annotationGuids())
            symbol = symbol || g.endsWith(QStringLiteral("~symbol"));
        QVERIFY(symbol);
        // Railings on both sides: one click on the stair.
        w.setTool(kimbim::MainWindow::Tool::Railing);
        QVERIFY(action(w, "actionRailingTool")->isChecked());
        QVERIFY(w.railStairAt({2.0, 1.0}));
        QCOMPARE(w.viewport()->elementCount(), 5);
        QVERIFY(!w.railStairAt({20.0, 20.0})); // nothing there
        // A ramp: Stair tool, ramp kind.
        w.setTool(kimbim::MainWindow::Tool::Stair);
        w.setStairShape(QStringLiteral("ramp"), QStringLiteral("straight"));
        w.twoPointTool()->click({1, -3});
        w.twoPointTool()->click({5, -3});
        QCOMPARE(w.viewport()->elementCount(), 6);
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.close());
    }

    void secondFloorWithTheTools()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString l1 = w.levelsBar()->activeStorey();
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(8, 0), QPointF(8, 6), QPointF(0, 6), QPointF(0, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::Door);
        w.hostTool()->setTolerance(0.05);
        w.hostTool()->click({4.0, 0.0});
        w.setTool(kimbim::MainWindow::Tool::None);
        QStringList walls;
        for (const QString& g : w.viewport()->guids())
            if (w.viewport()->typeOf(g) == QLatin1String("IfcWall"))
                walls << g;
        QCOMPARE(walls.size(), 4);
        QVERIFY(w.addLevel(QStringLiteral("Level 2"), 3.0));
        const QString l2 = w.levelsBar()->activeStorey();
        QVERIFY(l2 != l1);
        QVERIFY(w.copyToLevel(walls, l2));
        QCOMPARE(w.viewport()->elementCount(), 10); // 4 walls + door, twice

        w.levelsBar()->setActive(l1);
        w.setTool(kimbim::MainWindow::Tool::Stair);
        w.twoPointTool()->click({1, 1});
        w.twoPointTool()->click({5, 1});
        QCOMPARE(w.viewport()->elementCount(), 11);
        double x0, y0, z0, x1, y1, z1;
        w.viewport()->boundsOf({w.viewport()->guids().last()}).Get(x0, y0, z0, x1, y1, z1);
        QVERIFY(std::abs(z1 - 3.0) < 0.01); // up to Level 2

        w.levelsBar()->setActive(l2);
        w.setTool(kimbim::MainWindow::Tool::Slab);
        for (const QPointF& p : {QPointF(0, 0), QPointF(8, 0), QPointF(8, 6), QPointF(0, 6)})
            w.polygonTool()->click(p);
        w.polygonTool()->finish();
        const QString slab = w.viewport()->guids().last();
        QCOMPARE(w.viewport()->typeOf(slab), QString("IfcSlab"));
        w.setSelection({slab});
        w.setTool(kimbim::MainWindow::Tool::SlabOpening);
        QVERIFY(action(w, "actionSlabOpeningTool")->isChecked());
        for (const QPointF& p : {QPointF(1, 0.5), QPointF(5.8, 0.5), QPointF(5.8, 1.6), QPointF(1, 1.6)})
            w.polygonTool()->click(p);
        w.polygonTool()->finish();
        w.viewport()->boundsOf({slab}).Get(x0, y0, z0, x1, y1, z1);
        QVERIFY(std::abs(z1 - 3.0) < 0.01);
        QVERIFY(w.isDirty());
        QVERIFY(w.close());
    }

    void theGitDialogOpensOnARealProject()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        QTemporaryDir tmp;
        const QString nic = tmp.filePath(QStringLiteral("git.nic"));
        QVERIFY(w.saveAs(nic));
        QTimer::singleShot(0, [] {
            for (QWidget* top : QApplication::topLevelWidgets()) {
                if (auto* d = qobject_cast<kimbim::GitDialog*>(top)) {
                    auto* tabs = d->findChild<QTabWidget*>(QStringLiteral("gitTabs"));
                    QVERIFY(tabs);
                    QCOMPARE(tabs->count(), 4);
                    QVERIFY(d->findChild<QTableWidget*>(QStringLiteral("remoteTable")));
                    d->reject();
                }
            }
        });
        w.gitDialog(0);
    }

    // D402-D405: the structure's dialog has the members, walls, slabs and footings, and the code and the loads at hand.
    void structureDialog()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        auto& py = kimbim::PythonEngine::instance();
        const auto call = [&py](const char* f, const QStringList& a) { return py.callJson(f, a, nullptr).object(); };
        const auto type = [&](const char* f) { return call(f, {}).value("types").toArray().first().toObject().value("guid").toString(); };
        const QString level = call("storeys", {}).value("storeys").toArray().first().toObject().value("guid").toString();
        const QString upper = call("add_storey", {"Level 2", "3.0"}).value("guid").toString();
        const QVector<QPointF> c{{0, 0}, {5, 0}, {5, 5}, {0, 5}};
        const auto n = [](double v) { return QString::number(v); };
        for (int i = 0; i < 4; ++i) {
            const QPointF a = c[i], b = c[(i + 1) % 4];
            QVERIFY(call("create_column", {level, type("column_types"), n(a.x()), n(a.y()), "3.0"}).value("ok").toBool());
            QVERIFY(call("create_beam", {level, type("beam_types"), n(a.x()), n(a.y()), n(b.x()), n(b.y()), "3.0"}).value("ok").toBool());
        }
        QVERIFY(call("create_slab", {upper, type("slab_types"), "[[0,0],[5,0],[5,5],[0,5]]"}).value("ok").toBool());
        bool seen = false;
        QTimer::singleShot(0, &w, [&] {
            auto* d = qobject_cast<QDialog*>(QApplication::activeModalWidget());
            QVERIFY(d);
            const auto done = qScopeGuard([d] { d->reject(); });
            auto* show = d->findChild<QComboBox*>("engineeringTarget");
            auto* table = d->findChild<QTableWidget*>("engineeringTable");
            QVERIFY(show && table);
            QCOMPARE(table->rowCount(), 8);
            if (const QString shot = qEnvironmentVariable("SHOT"); !shot.isEmpty())
                d->grab().save(shot + "/structure.png");
            show->setCurrentIndex(show->findData("slabs"));
            QCOMPARE(table->rowCount(), 1);
            show->setCurrentIndex(show->findData("footings"));
            QCOMPARE(table->rowCount(), 4);
            d->findChild<QDoubleSpinBox*>("structureWind")->setValue(35.0);
            auto* code = d->findChild<QComboBox*>("structureCode");
            code->setCurrentIndex(code->findData("cirsoc"));
            emit code->activated(code->currentIndex());
            const QJsonObject s = call("engineering_settings", {"structure_settings"}).value("settings").toObject();
            QCOMPARE(s.value("wind_speed").toDouble(), 35.0);
            QCOMPARE(s.value("design_code").toString(), QStringLiteral("cirsoc"));
            QCOMPARE(s.value("uls").toObject().value("G").toDouble(), 1.2);
            if (const QString shot = qEnvironmentVariable("SHOT"); !shot.isEmpty())
                d->grab().save(shot + "/footings.png");
            seen = true;
        });
        action(w, "actionAnalyseStructure")->trigger();
        QVERIFY(seen);

        seen = false;
        QTimer::singleShot(0, &w, [&] {
            auto* d = qobject_cast<QDialog*>(QApplication::activeModalWidget());
            QVERIFY(d);
            const auto done = qScopeGuard([d] { d->reject(); });
            d->findChild<QComboBox*>()->setCurrentIndex(5); // structure
            auto* table = d->findChild<QTableWidget*>("engineeringSettingsTable");
            for (int i = 0; i < table->rowCount(); ++i)
                if (table->item(i, 0)->text() == QLatin1String("second_order")) {
                    auto* box = qobject_cast<QComboBox*>(table->cellWidget(i, 1));
                    QVERIFY(box);
                    QCOMPARE(box->count(), 3);
                    seen = true;
                }
            if (const QString shot = qEnvironmentVariable("SHOT"); !shot.isEmpty())
                d->grab().save(shot + "/settings.png");
        });
        action(w, "actionEngineeringSettings")->trigger();
        QVERIFY(seen);
    }

    // Slice 8: versioned projects: enable, save versions, history, compare colours, options.
    void versionedProjectFlow()
    {
        QTemporaryDir tmp;
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->finish();
        w.wallTool()->click({0, 3});
        w.wallTool()->click({5, 3});
        w.setTool(kimbim::MainWindow::Tool::None);
        const QStringList walls = w.viewport()->guids();
        QCOMPARE(walls.size(), 2);

        // D75: before versioning, the Versions menu offers to enable it and the button says "Versions".
        auto* versions = w.titleBar()->findChild<QToolButton*>(QStringLiteral("versionsButton"));
        QVERIFY(action(w, "actionEnableVersioning")->isVisible());
        QVERIFY(!action(w, "actionNewOption")->isVisible());
        QCOMPARE(versions->text(), QCoreApplication::translate("kimbim::MainWindow", "Versions"));
        QVERIFY(w.enableVersioning(tmp.filePath(QStringLiteral("proyecto ñ"))));
        QVERIFY(!action(w, "actionEnableVersioning")->isVisible());
        QVERIFY(action(w, "actionNewOption")->isVisible() && action(w, "actionShowHistory")->isVisible());
        QCOMPARE(versions->text(), QStringLiteral("main"));
        QCOMPARE(versions->menu(), w.findChild<QMenu*>(QStringLiteral("versionsMenu")));
        QCOMPARE(w.history().size(), 1);
        QVERIFY(!w.isDirty());
        QVERIFY(w.windowTitle().contains(QStringLiteral("proyecto ñ")));
        const QString first = w.history().first().toObject().value("id").toString();

        w.setSelection({walls[0]});
        QVERIFY(w.applyName(QStringLiteral("Muro sur")));
        QVERIFY(w.isDirty());
        QVERIFY(w.saveVersion(QStringLiteral("Rename the south wall")));
        QCOMPARE(w.history().size(), 2);
        QVERIFY(!w.isDirty());

        QVERIFY(w.compareWith(first));
        QCOMPARE(w.viewport()->coloredCount(), 1);
        QCOMPARE(w.compareChangeCount(), 1);
        w.endCompare();
        QCOMPARE(w.viewport()->coloredCount(), 0);

        QVERIFY(w.createOption(QStringLiteral("Option B")));
        QVERIFY(w.windowTitle().contains(QStringLiteral("Option B")));
        QCOMPARE(versions->text(), QStringLiteral("Option B"));
        QVERIFY(action(w, "option:Option B")->isChecked() && !action(w, "option:main")->isChecked());
        w.setSelection({walls[1]});
        QVERIFY(w.deleteSelection());
        QVERIFY(w.saveVersion(QStringLiteral("B without the north wall")));
        QCOMPARE(w.viewport()->elementCount(), 1);

        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.switchOption(QStringLiteral("main")));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(w.viewport()->elementCount(), 2); // main still has both walls
        QVERIFY(w.windowTitle().contains(QStringLiteral("main")));
        QVERIFY(!w.isDirty());
        // D75: switching from the Versions menu.
        action(w, "option:Option B")->trigger();
        QVERIFY(loaded.wait(60000));
        QCOMPARE(versions->text(), QStringLiteral("Option B"));
        QCOMPARE(w.viewport()->elementCount(), 1);
        QVERIFY(w.close());
    }

    // D399: the stored policy of the project's server. A member on the protected option is told once which
    // areas need approval, and Save version offers a new option; the work goes there.
    void protectedAreasWarnAndOfferAnOption()
    {
        auto call = [](const char* fn, const QStringList& args) {
            return kimbim::PythonEngine::instance().callJson(fn, args, nullptr).object();
        };
        QTemporaryDir tmp;
        const QString url = QStringLiteral("https://nicgit.example.com/ana/casa");
        const QString file = QString::fromLatin1(QCryptographicHash::hash(url.toUtf8(), QCryptographicHash::Sha256).toHex().first(32));
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        const auto restore = qScopeGuard([&] { call("set_app_paths", {QString()}); });
        QVERIFY(call("set_app_paths", {tmp.filePath("data")}).value("ok").toBool());
        QVERIFY(QDir(tmp.path()).mkpath("data/policies"));
        QFile policy(tmp.filePath("data/policies/" + file + ".json"));
        QVERIFY(policy.open(QIODevice::WriteOnly));
        policy.write(QJsonDocument(QJsonObject{{"url", url}, {"time", 1}, {"role", "member"}, {"default_option", "main"},
            {"options", QJsonObject{{"main", QJsonObject{{"rules", "all"}, {"levels", "all"}, {"project", "all"}, {"graphics", "changes"}}}}}}).toJson());
        policy.close();

        QVERIFY(w.newProject());
        QVERIFY(w.enableVersioning(tmp.filePath("casa")));
        QVERIFY(w.setProjectSettings({{"check_clearance", 0.06}}));
        QCoreApplication::processEvents();
        auto* strip = w.findChild<kimbim::StatusStrip*>();
        QVERIFY(strip);
        const QString rules = QCoreApplication::translate("kimbim::MainWindow", "Rules");
        const QString warning = QCoreApplication::translate("kimbim::MainWindow", "Needs approval from a lead: %1").arg(rules);
        QVERIFY(strip->message() != warning); // no remote, no policy

        QVERIFY(call("add_remote", {"origin", url + ".git"}).value("ok").toBool());
        QVERIFY(w.setProjectSettings({{"check_clearance", 0.07}}));
        QTRY_COMPARE(strip->message(), warning);
        strip->showMessage(QString());
        QVERIFY(w.setProjectSettings({{"check_clearance", 0.08}}));
        QCoreApplication::processEvents();
        QVERIFY(strip->message() != warning); // once

        // Locks: on the levels, in the dialogs, and beside the settings of a protected area.
        QVERIFY(!w.levelsBar()->combo()->itemIcon(0).isNull());
        auto lockIn = [&](const char* name, const char* object, const char* shotName) {
            bool found = false;
            QTimer::singleShot(0, &w, [&] {
                auto* d = qobject_cast<QDialog*>(QApplication::activeModalWidget());
                if (!d)
                    return;
                auto* lock = d->findChild<QWidget*>(object);
                found = lock && !lock->isHidden() && !lock->toolTip().isEmpty();
                if (const QString shot = qEnvironmentVariable("SHOT"); !shot.isEmpty())
                    d->grab().save(shot + "/" + shotName + ".png");
                d->reject();
            });
            action(w, name)->trigger();
            return found;
        };
        QVERIFY(lockIn("actionPenSets", "policyLock", "lock-pens"));
        QVERIFY(lockIn("actionLevels", "policyLock", "lock-levels"));
        QVERIFY(lockIn("actionProjectSettings", "seaLevelLock", "lock-settings"));
        QVERIFY(!lockIn("actionBuildingMaterials", "policyLock", "no-lock")); // types are not protected here

        bool seen = false;
        QTimer::singleShot(0, &w, [&] {
            auto* d = qobject_cast<QDialog*>(QApplication::activeModalWidget());
            QVERIFY(d);
            auto done = qScopeGuard([d] { d->reject(); });
            auto* option = d->findChild<QLineEdit*>("versionOption");
            auto* save = d->findChild<QDialogButtonBox*>()->button(QDialogButtonBox::Save);
            QVERIFY(option && save);
            QCOMPARE(d->findChild<QLabel*>("versionApproval")->text(), warning);
            QCOMPARE(option->text(), QStringLiteral("main 2"));
            option->clear();
            QVERIFY(!save->isEnabled());
            option->setText(QStringLiteral("Clearances"));
            d->findChild<QLineEdit*>("versionMessage")->setText(QStringLiteral("Wider clearance"));
            if (const QString shot = qEnvironmentVariable("SHOT"); !shot.isEmpty())
                d->grab().save(shot + "/save-version.png");
            done.dismiss();
            save->click();
            seen = true;
        });
        action(w, "actionSaveVersion")->trigger();
        QVERIFY(seen);
        QVERIFY(w.windowTitle().contains(QStringLiteral("Clearances")));
        QCOMPARE(w.history().size(), 2);
        QVERIFY(!w.isDirty());
    }

    // M5 exit (Slice 22): two design options are created, edited separately, compared and combined
    // with one conflict resolved in the UI.
    void m5ExitCombineOptions()
    {
        QTemporaryDir tmp;
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->finish();
        w.wallTool()->click({0, 3});
        w.wallTool()->click({5, 3});
        w.setTool(kimbim::MainWindow::Tool::None);
        const QStringList walls = w.viewport()->guids();
        QCOMPARE(walls.size(), 2);
        QVERIFY(w.enableVersioning(tmp.filePath(QStringLiteral("casa"))));

        // Option B: the south wall renamed, a third wall added.
        QVERIFY(w.createOption(QStringLiteral("Scheme B")));
        w.setSelection({walls[0]});
        QVERIFY(w.applyName(QStringLiteral("South wall (B)")));
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 6});
        w.wallTool()->click({5, 6});
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.saveVersion(QStringLiteral("B: rename, third wall")));

        // main: the same wall renamed differently.
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.switchOption(QStringLiteral("main")));
        QVERIFY(loaded.wait(60000));
        w.setSelection({walls[0]});
        QVERIFY(w.applyName(QStringLiteral("South wall (A)")));
        QVERIFY(w.saveVersion(QStringLiteral("A: rename")));

        // Compared.
        QVERIFY(w.compareWith(QStringLiteral("Scheme B"), QStringLiteral("WORKING")));
        QCOMPARE(w.compareChangeCount(), 2); // the renamed wall and the third wall
        w.endCompare();

        // Combined in the dialog: one conflict, resolved by choosing the other option's name.
        auto bridge = [](const char* fn, const QStringList& args) {
            QString error;
            return kimbim::PythonEngine::instance().callJson(fn, args, &error).object();
        };
        kimbim::CombineDialog dialog(bridge, {QStringLiteral("Scheme B")});
        QCOMPARE(dialog.option(), QStringLiteral("Scheme B"));
        QCOMPARE(dialog.table()->rowCount(), 1);
        QVERIFY(dialog.table()->item(0, 0)->text().contains(QStringLiteral("IfcWall")));
        QVERIFY(!dialog.combineButton()->isEnabled()); // a choice is needed first
        QVERIFY(dialog.choose(0, QStringLiteral("theirs")));
        QVERIFY(dialog.combineButton()->isEnabled());
        loaded.clear();
        QVERIFY(w.combineOptions(dialog.option(), dialog.resolutions()));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(w.viewport()->elementCount(), 3); // both options' work
        QVERIFY(w.viewport()->coloredCount() >= 2); // what B brought (green), the choice (orange)
        QVERIFY(w.isDirty()); // reviewed before saving
        QVERIFY(w.saveVersion(QStringLiteral("Combine Scheme B")));
        const QJsonObject top = w.history().first().toObject();
        QCOMPARE(top.value("parents").toArray().size(), 2);
        QVERIFY(action(w, "actionCombineOptions"));
        QVERIFY(w.close());
    }

    // Slice 20: milestones, object history, before/after, deleting an option.
    void sheetRefreshedMidDragStillMovesTheDraggedDrawing()
    {
        // The drag kept an index into the placed drawings; a sheet refresh (a background generation
        // finishing) replaced them mid-drag, and paint/release read past the end of the list.
        kimbim::DrawingView view(QStringLiteral("sheet:A01"));
        view.resize(400, 300);
        view.setPlaced({{QStringLiteral("d1"), QRectF(0, 0, 50, 50)}, {QStringLiteral("d2"), QRectF(60, 0, 50, 50)}});
        QSignalSpy moved(&view, &kimbim::DrawingView::placedMoved);
        const QPointF from = (QPointF(80, 10) - view.toPaper(QPointF(0, 0))) * view.zoom(); // on d2
        QTest::mousePress(&view, Qt::LeftButton, {}, from.toPoint());
        view.setPlaced({{QStringLiteral("d1"), QRectF(0, 0, 50, 50)}}); // d2's plan was deleted meanwhile
        QTest::mouseMove(&view, (from + QPointF(20, 20)).toPoint());
        view.repaint();
        QTest::mouseRelease(&view, Qt::LeftButton, {}, (from + QPointF(20, 20)).toPoint());
        QCOMPARE(moved.size(), 1);
        QCOMPARE(moved.at(0).at(0).toString(), QStringLiteral("d2"));
    }

    // D74: a legend placed on a sheet tab is drawn, dragged and removed like a placed drawing.
    // A drawing list and a sheet list are tables on the sheet, dragged and removed like drawings.
    void sheetListsGoOnTheSheet()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString number = w.addSheet(QStringLiteral("A3"), QStringLiteral("Tables"));
        QVERIFY(!number.isEmpty());
        QVERIFY(w.placeSheetList(number, QStringLiteral("drawings")));
        QVERIFY(w.placeSheetList(number, QStringLiteral("sheets")));
        kimbim::DrawingView* view = w.sheetView(number);
        QVERIFY(view);
        int lists = 0;
        for (const kimbim::DrawingView::Placed& p : view->placed())
            lists += p.guid.startsWith(QLatin1String("list:")) ? 1 : 0;
        QCOMPARE(lists, 2);
    }

    void sheetLegendPlacedDraggedRemoved()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString number = w.addSheet(QStringLiteral("A3"), QStringLiteral("Legend"));
        QVERIFY(!number.isEmpty());
        QVERIFY(w.placeLegend(number));
        kimbim::DrawingView* view = w.sheetView(number);
        QVERIFY(view);
        QString id;
        for (const auto& p : view->placed())
            if (p.guid.startsWith(QLatin1String("legend:")))
                id = p.guid;
        QVERIFY(!id.isEmpty());
        auto legends = [number] {
            for (const auto& v : kimbim::PythonEngine::instance().callJson("sheets", {}).object().value("sheets").toArray())
                if (v.toObject().value("number").toString() == number)
                    return v.toObject().value("legends").toArray();
            return QJsonArray();
        };
        emit view->placedMoved(id, QPointF(200, 150));
        QCOMPARE(legends().first().toObject().value("x").toDouble(), 200.0);
        emit view->placedRemoveRequested(id);
        QVERIFY(legends().isEmpty());
        QVERIFY(std::none_of(view->placed().begin(), view->placed().end(),
            [](const kimbim::DrawingView::Placed& p) { return p.guid.startsWith(QLatin1String("legend:")); }));
    }

    // D91: the title block is dragged like a drawing and its fields edited; both stay with the sheet.
    void sheetTitleBlockDraggedAndFieldsEdited()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString number = w.addSheet(QStringLiteral("A3"), QStringLiteral("Title block"));
        QVERIFY(!number.isEmpty());
        QVERIFY(w.openSheet(number));
        kimbim::DrawingView* view = w.sheetView(number);
        QVERIFY(view);
        QVERIFY(std::any_of(view->placed().begin(), view->placed().end(),
            [](const kimbim::DrawingView::Placed& p) { return p.guid == QLatin1String("titleblock"); }));
        emit view->placedMoved(QStringLiteral("titleblock"), QPointF(15, 20));
        QCOMPARE(w.titleBlock(number).value("x").toDouble(), 15.0);
        QCOMPARE(w.titleBlock(number).value("y").toDouble(), 20.0);
        QVERIFY(w.setTitleBlock(number, QJsonObject{{"fields", QJsonObject{{"project", "Casa"},
            {"client", "Ana"}, {"title", "Planta baja"}}}}));
        const QJsonObject fields = w.titleBlock(number).value("fields").toObject();
        QCOMPARE(fields.value("project").toString(), QStringLiteral("Casa"));
        QCOMPARE(fields.value("client").toString(), QStringLiteral("Ana"));
        QCOMPARE(fields.value("title").toString(), QStringLiteral("Planta baja"));
        QVERIFY(w.exportSheet(number, QDir::temp().filePath(QStringLiteral("kimbim-title-block.svg"))));
        emit view->placedRemoveRequested(QStringLiteral("titleblock")); // it cannot be removed
        QCOMPARE(w.titleBlock(number).value("x").toDouble(), 15.0);
    }

    void combineDialogPreviewsOncePerChoice()
    {
        // A choice queued a refresh and choose() refreshed again: the three-way merge ran twice.
        int previews = 0;
        kimbim::CombineDialog::Bridge bridge = [&previews](const char* fn, const QStringList&) {
            if (QByteArray(fn) == "combine_preview")
                ++previews;
            const QJsonObject conflict{{"id", "o/W#Name"}, {"kind", "attribute"}, {"attribute", "Name"},
                {"options", QJsonArray{"ours", "theirs"}}};
            return QJsonObject{{"ok", true}, {"status", "merge"}, {"conflicts", QJsonArray{conflict}},
                {"unresolved", QJsonArray{}}, {"from_theirs", QJsonArray{}}};
        };
        kimbim::CombineDialog dialog(bridge, {QStringLiteral("Scheme B")});
        QCoreApplication::processEvents();
        previews = 0;
        QVERIFY(dialog.choose(0, QStringLiteral("theirs")));
        QCoreApplication::processEvents();
        QCOMPARE(previews, 1);
    }

    void milestonesHistoryAndDeleteOption()
    {
        QTemporaryDir tmp;
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.setTool(kimbim::MainWindow::Tool::None);
        const QString wall = w.viewport()->guids().first();
        QVERIFY(w.enableVersioning(tmp.filePath(QStringLiteral("hitos"))));
        const QString first = w.history().first().toObject().value("id").toString();
        QVERIFY(w.addMilestone(QStringLiteral("Concept")));
        QCOMPARE(w.history().first().toObject().value("milestones").toArray().first().toString(), QStringLiteral("Concept"));
        w.setSelection({wall});
        QVERIFY(w.applyName(QStringLiteral("Muro sur")));
        QVERIFY(!w.addMilestone(QStringLiteral("Schematic design"))); // unsaved changes: save first
        QVERIFY(w.saveVersion(QStringLiteral("Rename")));
        const QJsonArray steps = w.objectHistory(wall).value("versions").toArray();
        QCOMPARE(steps.size(), 2);
        QCOMPARE(steps.first().toObject().value("change").toString(), QStringLiteral("modified"));
        const QJsonObject ba = w.beforeAfter(wall, first);
        QVERIFY(ba.value("ok").toBool());
        bool nameChanged = false;
        for (const auto& row : ba.value("rows").toArray())
            nameChanged |= row.toObject().value("field").toString() == QLatin1String("Name") && row.toObject().value("changed").toBool();
        QVERIFY(nameChanged);
        QVERIFY(w.compareWith(QStringLiteral("Concept"))); // milestones compare by name
        QCOMPARE(w.compareChangeCount(), 1);
        w.endCompare();
        QVERIFY(w.createOption(QStringLiteral("Scheme B")));
        QVERIFY(!w.deleteOption(QStringLiteral("Scheme B"))); // the current option
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.switchOption(QStringLiteral("main")));
        QVERIFY(loaded.wait(60000));
        QVERIFY(w.deleteOption(QStringLiteral("Scheme B")));
        QVERIFY(action(w, "actionAddMilestone") && action(w, "actionObjectHistory") && action(w, "actionDeleteOption"));
        QVERIFY(w.close());
    }

    // Feedback: the plan cut height is a slider at the right of the 3D view; using it turns the cut on.
    void planCutSliderBesideTheView()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        auto* slider = w.findChild<QSlider*>(QStringLiteral("planCutSlider"));
        QVERIFY(slider);
        QCOMPARE(slider->orientation(), Qt::Vertical);
        QCOMPARE(w.viewport()->clipPlaneCount(), 0);
        slider->setValue(150); // centimetres above the level
        QVERIFY(action(w, "actionPlanCut")->isChecked());
        QCOMPARE(w.viewport()->clipPlaneCount(), 1);
        QCOMPARE(w.planCutHeight(), 1.5);
        w.setPlanCutHeight(2.0); // the toolbar field drives the slider too
        QCOMPARE(slider->value(), 200);
        QVERIFY(w.close());
    }

    // Owner feedback: editing a length in the Properties panel changes the element.
    void editingDimensionsInThePanelChangesGeometry()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.setTool(kimbim::MainWindow::Tool::None);
        const QString wall = w.viewport()->guids().first();
        w.setSelection({wall});
        QVERIFY(w.applyPropertyEdit(QStringLiteral("Dimensions"), QStringLiteral("Length"), QJsonValue(6.5)));
        double x0, y0, z0, x1, y1, z1;
        w.viewport()->boundsOf({wall}).Get(x0, y0, z0, x1, y1, z1);
        QVERIFY(std::abs((x1 - x0) - 6.5) < 0.01);
        QVERIFY(w.applyPropertyEdit(QStringLiteral("Dimensions"), QStringLiteral("Height"), QJsonValue(4.0)));
        w.viewport()->boundsOf({wall}).Get(x0, y0, z0, x1, y1, z1);
        QVERIFY(std::abs(z1 - 4.0) < 0.01);
        QVERIFY(!w.applyPropertyEdit(QStringLiteral("Dimensions"), QStringLiteral("Thickness"), QJsonValue(0.5)));
        QVERIFY(w.close());
    }

    // Owner feedback: drag to move — pressing on a selected element and dragging moves the selection
    // (snapped: here 0.97 m becomes 1 m on the grid... the angle snap keeps it straight).
    void draggingASelectedElementMovesIt()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.setTool(kimbim::MainWindow::Tool::None);
        const QString wall = w.viewport()->guids().first();
        w.setSelection({wall});
        double x0, y0, z0, x1, y1, z1;
        w.viewport()->boundsOf({wall}).Get(x0, y0, z0, x1, y1, z1);
        const double before = (y0 + y1) / 2; // D97: the body lies beside the drawn line (its reference line)
        w.dragMoveTo(QPointF(2.5, 0.0), QPointF(2.52, -1.004), 0.05, Qt::NoModifier); // preview only
        QVERIFY(w.dragFinished(QPointF(2.5, 0.0), QPointF(2.52, -1.004), 0.05, Qt::NoModifier));
        w.viewport()->boundsOf({wall}).Get(x0, y0, z0, x1, y1, z1);
        QVERIFY(std::abs((y0 + y1) / 2 - (before - 1.0)) < 0.01); // moved straight down 1 m (90 degree snap)
        QVERIFY(std::abs(x0 - (-0.15)) < 0.02 || std::abs(x0) < 0.02);
        QVERIFY(!w.dragFinished(QPointF(1, 1), QPointF(1, 1), 0.05, Qt::NoModifier)); // no movement
        QVERIFY(w.close());
    }

    // Owner feedback: layers as boundaries, views as collections of layers.
    void layersAndViews()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->finish();
        w.wallTool()->click({0, 3});
        w.wallTool()->click({5, 3});
        w.setTool(kimbim::MainWindow::Tool::None);
        QStringList walls = w.viewport()->guids();
        QVERIFY(w.columnAt(QPointF(8, 0)));
        QCOMPARE(w.viewport()->visibleElementCount(), 3);

        QVERIFY(w.createLayer(QStringLiteral("A-WALL")));
        w.setSelection(walls);
        QVERIFY(w.assignSelectionToLayer(QStringLiteral("A-WALL")));
        w.setLayerVisible(QStringLiteral("A-WALL"), false);
        QCOMPARE(w.viewport()->visibleElementCount(), 1);
        QVERIFY(w.saveView(QStringLiteral("Structure")));
        w.setLayerVisible(QStringLiteral("A-WALL"), true);
        QCOMPARE(w.viewport()->visibleElementCount(), 3);
        QVERIFY(w.applyView(QStringLiteral("Structure")));
        QCOMPARE(w.viewport()->visibleElementCount(), 1);
        w.setLayerVisible(QStringLiteral("A-WALL"), true);
        w.setLayerLocked(QStringLiteral("A-WALL"), true);
        QVERIFY(w.viewport()->isLocked(walls[0]));
        QVERIFY(w.close());
    }

    // Owner feedback: "models" — an apartment drawn once and placed on many levels.
    void modelsPlacedOnLevels()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString level = w.levelsBar()->activeStorey();
        QVERIFY(w.createModel(QStringLiteral("Apartment A")));
        const QString model = w.levelsBar()->activeStorey();
        QVERIFY(model != level); // the new model is where we draw now
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->click({5, 3});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        const QStringList inModel = w.viewport()->guids();
        QCOMPARE(w.viewport()->visibleElementCount(), 2);
        w.levelsBar()->setActive(level);
        QCOMPARE(w.viewport()->visibleElementCount(), 0); // models aren't part of the building

        w.setTool(kimbim::MainWindow::Tool::PlaceModel);
        QVERIFY(w.placeModelAt(QPointF(10, 0), false));
        QVERIFY(w.placeModelAt(QPointF(10, 10), true));
        w.setTool(kimbim::MainWindow::Tool::None);
        QCOMPARE(w.viewport()->visibleElementCount(), 4);

        QString part;
        for (const QString& g : w.viewport()->guids())
            if (!inModel.contains(g))
                part = g;
        w.setSelection({part});
        QCOMPARE(w.selection().size(), 2); // a click on an instance takes the whole instance

        w.levelsBar()->setActive(model);
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 3});
        w.wallTool()->click({0, 0});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.updateModelInstances());
        w.levelsBar()->setActive(level);
        QCOMPARE(w.viewport()->visibleElementCount(), 6);

        w.setSelection({part});
        QVERIFY(w.explodeSelectedInstance());
        w.setSelection({part});
        QCOMPARE(w.selection().size(), 1);
        QVERIFY(w.close());
    }

    // Owner feedback: architects put labels, dimensions and marks on the plan.
    void planAnnotations()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(w.addAnnotation(QStringLiteral("text"), {QPointF(1, 2)}, QStringLiteral("Living room")));
        QVERIFY(w.addAnnotation(QStringLiteral("mark"), {QPointF(3, 3)}, QStringLiteral("A")));
        QCOMPARE(w.viewport()->annotationCount(), 2);

        // The dimension tool: click both ends, then where the dimension line goes.
        w.setTool(kimbim::MainWindow::Tool::Dimension);
        for (const QPointF p : {QPointF(0, 0), QPointF(4.5, 0), QPointF(2, -1)})
            emit w.viewport()->workPointClicked(p, 0.01, Qt::NoModifier);
        w.setTool(kimbim::MainWindow::Tool::None);
        QCOMPARE(w.viewport()->annotationCount(), 3);
        QVERIFY(w.viewport()->annotationTexts().contains(QStringLiteral("4.50")));

        // Slice 15: Shift+click chains more points; the Leader tool points at something.
        w.setTool(kimbim::MainWindow::Tool::Dimension);
        emit w.viewport()->workPointClicked(QPointF(0, 5), 0.01, Qt::NoModifier);
        emit w.viewport()->workPointClicked(QPointF(3, 5), 0.01, Qt::NoModifier);
        emit w.viewport()->workPointClicked(QPointF(7, 5), 0.01, Qt::ShiftModifier);
        emit w.viewport()->workPointClicked(QPointF(2, 6), 0.01, Qt::NoModifier);
        QVERIFY(w.viewport()->annotationTexts().contains(QStringLiteral("3.00 4.00")));
        w.setTool(kimbim::MainWindow::Tool::Leader);
        emit w.viewport()->workPointClicked(QPointF(1, 1), 0.01, Qt::NoModifier);
        emit w.viewport()->workPointClicked(QPointF(2, 2), 0.01, Qt::NoModifier);
        w.setTool(kimbim::MainWindow::Tool::None);
        QCOMPARE(w.viewport()->annotationCount(), 5);
        QVERIFY(w.viewport()->annotationTexts().contains(QStringLiteral("Note")));

        // Annotations are selectable, deletable, and live on a level.
        const QString label = w.viewport()->annotationGuids().first();
        w.viewport()->selectGuids({label});
        QCOMPARE(w.viewport()->selectedGuids(), QStringList{label});
        w.setSelection({label});
        QCOMPARE(w.viewport()->typeOf(label), QStringLiteral("IfcAnnotation"));
        QVERIFY(w.deleteSelection());
        QCOMPARE(w.viewport()->annotationCount(), 4);
        QVERIFY(w.addLevel(QStringLiteral("Level 2"), 3.0));
        QCOMPARE(w.viewport()->annotationCount(), 0); // each level has its own
        QVERIFY(w.close());
    }

    // D155: marquee selection is a checkable selection mode.
    void marqueeSelectionMode()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QAction* a = action(w, "actionMarqueeSelection");
        QVERIFY(a->isCheckable());
        kimbim::Viewport::setMarqueeSelection(false);
        a->trigger();
        QVERIFY(kimbim::Viewport::marqueeSelection());
        a->trigger();
        QVERIFY(!kimbim::Viewport::marqueeSelection());
    }

    // D153: a split view is a second viewport beside the active one, with its own key and camera.
    void splitViewCreatesASecondViewport()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QStringList before = w.dockLayout()->viewKeys();
        action(w, "actionSplitView")->trigger();
        const QStringList after = w.dockLayout()->viewKeys();
        QCOMPARE(after.size(), before.size() + 1);
        const QString key = after.last();
        QVERIFY(key.startsWith(QLatin1String("3d:split")));
        QVERIFY(w.dockLayout()->view(key));
        QVERIFY(w.viewport());
        QVERIFY(w.viewport()->isWalkMode() == false);
        emit w.dockLayout()->closeRequested(key);
        QCOMPARE(w.dockLayout()->viewKeys().size(), before.size());
    }

    // D152: walk mode is a first-person camera: W/S move it and Esc leaves.
    void walkModeMovesTheCamera()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.show();
        QVERIFY(QTest::qWaitForWindowExposed(&w));
        kimbim::Viewport* v = w.viewport();
        const gp_Pnt before = v->view()->Camera()->Eye();
        v->setWalkMode(true);
        QVERIFY(v->isWalkMode());
        QVERIFY(!v->view()->Camera()->IsOrthographic());
        QTest::keyPress(v, Qt::Key_W);
        QTest::qWait(250);
        QTest::keyRelease(v, Qt::Key_W);
        QVERIFY(v->view()->Camera()->Eye().Distance(before) > 0.05);
        QTest::keyClick(v, Qt::Key_Escape);
        QVERIFY(!v->isWalkMode());
    }

    // D137: a 3D document is an axonometric of the model from the active 3D view, editable and
    // regenerable like any other drawing.
    void threeDDocumentGeneratesAnAxonometric()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(8, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        action(w, "actionCreate3DDocument")->trigger();

        auto& py = kimbim::PythonEngine::instance();
        QString guid;
        for (const auto& v : py.callJson("drawings", {}, nullptr).object().value("drawings").toArray()) {
            const QJsonObject d = v.toObject();
            if (d.value("kind").toString() == QLatin1String("3d")) {
                guid = d.value("guid").toString();
                QVERIFY(d.value("direction").toArray().size() == 3);
                QVERIFY(d.value("up").toArray().size() == 3);
            }
        }
        QVERIFY(!guid.isEmpty());
        QVERIFY(w.openDrawing(guid));
        QTRY_VERIFY_WITH_TIMEOUT(w.drawingView(guid)->hasDrawing(), 60000);
        const QByteArray svg = w.drawingView(guid)->svg();
        QVERIFY(!svg.isEmpty());
        QVERIFY(svg.contains("<svg"));
        QVERIFY(svg.contains("<path"));
    }

    // D395: the bill of quantities on sheets, from one command.
    void quantitySheetsAreMadeAndOpened()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        action(w, "actionQuantitySheets")->trigger(); // an empty model: nothing happens
        auto& py = kimbim::PythonEngine::instance();
        const auto sheets = [&py] { return py.callJson("sheets", {}, nullptr).object().value("sheets").toArray(); };
        const int before = int(sheets().size());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(8, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        action(w, "actionQuantitySheets")->trigger();
        QCOMPARE(int(sheets().size()), before + 1);
        action(w, "actionQuantitySheets")->trigger(); // the same sheet again
        QCOMPARE(int(sheets().size()), before + 1);
        action(w, "actionUndo")->trigger();
        action(w, "actionUndo")->trigger();
        QCOMPARE(int(sheets().size()), before);
    }

    // D393: the palette's 2D tools draw on the elevation in the front tab, with its snaps and undo.
    void toolsDrawOnAnElevation()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1300, 850);
        QVERIFY(w.newProject());
        w.show();
        QVERIFY(QTest::qWaitForWindowExposed(&w));
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(8, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);

        auto& py = kimbim::PythonEngine::instance();
        const auto south = [&py] {
            for (const auto& v : py.callJson("drawings", {}, nullptr).object().value("drawings").toArray())
                if (v.toObject().value("side").toString() == QLatin1String("south"))
                    return v.toObject().value("guid").toString();
            return QString();
        };
        if (south().isEmpty())
            py.callJson("create_drawings", {}, nullptr);
        const QString guid = south();
        QVERIFY(!guid.isEmpty());
        QVERIFY(w.openDrawing(guid));
        kimbim::DrawingView* view = w.drawingView(guid);
        QTRY_VERIFY_WITH_TIMEOUT(view->hasDrawing() && !view->isStale(), 60000);
        QVERIFY(view->isDrawable());

        // The pointer and view coordinates agree both ways, and the wall's corners snap.
        const QPointF p(3.0, 1.5), back = view->widgetToView(view->viewToWidget(p));
        QVERIFY(std::hypot(back.x() - p.x(), back.y() - p.y()) < 1e-6);
        QVERIFY(!view->snapPoints().isEmpty());

        const auto click = [view](QPointF at) {
            QTest::mouseClick(view, Qt::LeftButton, {}, view->viewToWidget(at).toPoint());
        };
        w.setTool(kimbim::MainWindow::Tool::Line);
        click({2.0, 1.0});
        click({6.0, 1.0});
        QTRY_COMPARE(view->marks().size(), 1);
        QVERIFY(!view->isStale()); // the linework was not generated again
        const QString line = view->marks().first().guid;
        QVERIFY(view->svg().contains(line.toUtf8()));
        const QVector<QPointF> ends = view->marks().first().curves.first();
        QVERIFY(std::abs(std::abs(ends.first().x() - ends.last().x()) - 4.0) < 0.1);
        QVERIFY(std::abs(ends.first().y() - 1.0) < 0.1);

        w.setTool(kimbim::MainWindow::Tool::Dimension);
        for (const QPointF& q : {QPointF(2.0, 1.0), QPointF(6.0, 1.0), QPointF(4.0, 2.0)})
            click(q);
        QTRY_COMPARE(view->marks().size(), 2);

        // Without a tool a click selects the line, a drag moves it and Delete removes it.
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(!w.viewport()->isVisible());
        click({3.0, ends.first().y()});
        QCOMPARE(view->selectedMark(), line);
        QCOMPARE(w.selection(), QStringList{line});
        const QPoint from = view->viewToWidget({3.0, ends.first().y()}).toPoint();
        QTest::mousePress(view, Qt::LeftButton, {}, from);
        QTest::mouseMove(view, from + QPoint(0, 30));
        QTest::mouseRelease(view, Qt::LeftButton, {}, from + QPoint(0, 30));
        const auto lineY = [&] {
            for (const auto& m : view->marks())
                if (m.guid == line)
                    return m.curves.first().first().y();
            return 1e9;
        };
        QTRY_VERIFY(lineY() < ends.first().y() - 0.01);
        action(w, "actionDelete")->trigger();
        QTRY_COMPARE(view->marks().size(), 1);
        action(w, "actionUndo")->trigger();
        QTRY_COMPARE(view->marks().size(), 2);

        // D401: a handle of the selected line moves its end; Trim cuts it at a drawn line.
        const auto mark = [&](const QString& guid) {
            for (const auto& m : view->marks())
                if (m.guid == guid)
                    return m;
            return kimbim::DrawingView::Mark{};
        };
        const double y = mark(line).points.first().y();
        click({3.0, y});
        QCOMPARE(view->selectedMark(), line);
        const QPointF end = mark(line).points.last();
        QVERIFY(view->handleAt(view->viewToWidget(end)).has_value());
        const QPoint grip = view->viewToWidget(end).toPoint();
        QTest::mousePress(view, Qt::LeftButton, {}, grip);
        QTest::mouseMove(view, grip + QPoint(-40, -25));
        QTest::mouseRelease(view, Qt::LeftButton, {}, grip + QPoint(-40, -25));
        QTRY_VERIFY(mark(line).points.last().y() > y + 0.01);
        QCOMPARE(mark(line).points.first().y(), y);
        action(w, "actionUndo")->trigger();
        QTRY_COMPARE(mark(line).points.last(), end);

        w.setTool(kimbim::MainWindow::Tool::Line);
        click({4.0, 0.3});
        click({4.0, 2.7});
        QTRY_COMPARE(view->marks().size(), 3);
        w.setTool(kimbim::MainWindow::Tool::Trim);
        click({4.0, 2.4});
        click({3.0, y}); // the side to keep
        QTRY_VERIFY(std::abs(mark(line).points.last().x() - 4.0) < 0.1);

        // Alt+click with the Fill tool fills the wall's face; the Tag tool names the wall.
        w.setTool(kimbim::MainWindow::Tool::Fill);
        QTest::mouseClick(view, Qt::LeftButton, Qt::AltModifier, view->viewToWidget({7.0, 2.8}).toPoint());
        QTRY_COMPARE(view->marks().size(), 4);
        w.setTool(kimbim::MainWindow::Tool::Tag);
        click({7.0, 2.5});
        QTRY_COMPARE(view->marks().size(), 5);

        if (const QString shot = qEnvironmentVariable("SHOT"); !shot.isEmpty()) {
            w.setTool(kimbim::MainWindow::Tool::None);
            click({3.4, y});
            view->grab().save(shot + "/elevation.png");
        }
        // The options strip is on the drawing while a tool draws; closing the tab keeps it alive.
        w.setTool(kimbim::MainWindow::Tool::Line);
        emit w.dockLayout()->closeRequested(w.dockLayout()->current());
        w.setTool(kimbim::MainWindow::Tool::Line);
        w.setTool(kimbim::MainWindow::Tool::None);
    }

    void sectionPathsAndObliqueCuts()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(8, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);

        auto* shape = w.findChild<QComboBox*>(QStringLiteral("sectionShape"));
        QVERIFY(shape);
        shape->setCurrentIndex(shape->findData(QStringLiteral("polyline")));
        w.setTool(kimbim::MainWindow::Tool::Section);
        for (const QPointF& p : {QPointF(2, -3), QPointF(6, -3), QPointF(6, 3)})
            emit w.viewport()->workPointClicked(p, 0.01, Qt::NoModifier);
        emit w.viewport()->drawingConfirmed();
        emit w.viewport()->workPointClicked(QPointF(4, 0), 0.01, Qt::NoModifier);
        w.setTool(kimbim::MainWindow::Tool::None);
        const QString bent = w.drawingGuid(QStringLiteral("Section 1"));
        QVERIFY(!bent.isEmpty());
        auto& py = kimbim::PythonEngine::instance();
        QJsonObject d;
        for (const auto& v : py.callJson("drawings", {}, nullptr).object().value("drawings").toArray())
            if (v.toObject().value("guid").toString() == bent)
                d = v.toObject();
        QCOMPARE(d.value("points").toArray().size(), 3);
        QCOMPARE(d.value("bulges").toArray().size(), 2);
        QCOMPARE(d.value("tilt").toDouble(), 0.0);
        QVERIFY(w.openDrawing(bent));
        QTRY_VERIFY_WITH_TIMEOUT(w.drawingView(bent)->hasDrawing(), 60000);
        QVERIFY(!w.drawingView(bent)->svg().isEmpty());
        QVERIFY(w.drawingView(bent)->paperSize().width() > 5);

        // D110: the Stretch tool grips the marker's vertices; the path follows.
        w.setTool(kimbim::MainWindow::Tool::Stretch);
        emit w.viewport()->workPointClicked(QPointF(2, -3), 0.2, Qt::NoModifier);
        emit w.viewport()->workPointClicked(QPointF(1, -3.5), 0.2, Qt::NoModifier);
        w.setTool(kimbim::MainWindow::Tool::None);
        QJsonObject moved;
        for (const auto& v : py.callJson("drawings", {}, nullptr).object().value("drawings").toArray())
            if (v.toObject().value("guid").toString() == bent)
                moved = v.toObject();
        QCOMPARE(moved.value("points").toArray().size(), 3);
        QVERIFY(std::abs(moved.value("points").toArray().first().toArray().first().toDouble() - 1.0) < 1e-6);

        // Clicking an edge's middle adds a vertex there (and picks it up); the next click puts it down.
        w.setTool(kimbim::MainWindow::Tool::Stretch);
        emit w.viewport()->workPointClicked(QPointF(3.5, -3.25), 0.2, Qt::NoModifier);
        emit w.viewport()->workPointClicked(QPointF(3.5, -2.5), 0.2, Qt::NoModifier);
        w.setTool(kimbim::MainWindow::Tool::None);
        QJsonObject added;
        for (const auto& v : py.callJson("drawings", {}, nullptr).object().value("drawings").toArray())
            if (v.toObject().value("guid").toString() == bent)
                added = v.toObject();
        QCOMPARE(added.value("points").toArray().size(), 4);
        QCOMPARE(added.value("bulges").toArray().size(), 3);

        // D110: the Section group in Properties edits the drawing's own view.
        w.setSelection({bent});
        emit w.propertiesPanel()->propertyEdited(QStringLiteral("Section"), QString::fromUtf8("Tilt (°)"),
            QJsonValue(12.0));
        QJsonObject tilted;
        for (const auto& v : py.callJson("drawings", {}, nullptr).object().value("drawings").toArray())
            if (v.toObject().value("guid").toString() == bent)
                tilted = v.toObject();
        QCOMPARE(tilted.value("tilt").toDouble(), 12.0);

        // D110: a curved section: start, end, a point on the arc, then the side it looks at.
        shape->setCurrentIndex(shape->findData(QStringLiteral("curve")));
        w.setTool(kimbim::MainWindow::Tool::Section);
        for (const QPointF& p : {QPointF(0, -4), QPointF(8, -4), QPointF(4, -2), QPointF(4, 0)})
            emit w.viewport()->workPointClicked(p, 0.01, Qt::NoModifier);
        w.setTool(kimbim::MainWindow::Tool::None);
        const QString curved = w.drawingGuid(QStringLiteral("Section 2"));
        QVERIFY(!curved.isEmpty());
        QJsonObject c;
        for (const auto& v : py.callJson("drawings", {}, nullptr).object().value("drawings").toArray())
            if (v.toObject().value("guid").toString() == curved)
                c = v.toObject();
        QCOMPARE(c.value("points").toArray().size(), 2);
        QCOMPARE(c.value("bulges").toArray().size(), 1);
        QVERIFY(std::abs(c.value("bulges").toArray().first().toDouble()) > 0.1);

        // An oblique section: the cut plane tilts about the line; the drawing follows.
        const QJsonObject tiltResult = py.callJson("set_drawing_tilt", {curved, QStringLiteral("25")}).object();
        QVERIFY(tiltResult.value("ok").toBool());
        QJsonObject t;
        for (const auto& v : py.callJson("drawings", {}, nullptr).object().value("drawings").toArray())
            if (v.toObject().value("guid").toString() == curved)
                t = v.toObject();
        QCOMPARE(t.value("tilt").toDouble(), 25.0);
        QVERIFY(w.openDrawing(curved));
        QTRY_VERIFY_WITH_TIMEOUT(w.drawingView(curved)->hasDrawing(), 60000);
        QVERIFY(!w.drawingView(curved)->svg().isEmpty());
        QVERIFY(w.drawingView(curved)->paperSize().width() > 5);
    }


    void sectionsAndElevations()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        // D61: a new project has Archicad's four template elevations, listed and marked in plan.
        QCOMPARE(w.drawingsPanel()->count(), 5);
        w.viewport()->set3DView();
        QCOMPARE(w.viewport()->markerCount(), 0); // plan symbols, not shown in 3D (Archicad)
        action(w, "actionPlanView")->trigger();
        QCOMPARE(w.viewport()->markerCount(), 4);
        QCOMPARE(w.viewport()->annotationCount(), 0); // markers are not plan annotations

        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(8, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);

        // The Section tool (D61): two clicks for the line, a third for the side it looks at.
        w.setTool(kimbim::MainWindow::Tool::Section);
        for (const QPointF p : {QPointF(4, -2), QPointF(4, 6), QPointF(6, 0)})
            emit w.viewport()->workPointClicked(p, 0.01, Qt::NoModifier);
        w.setTool(kimbim::MainWindow::Tool::None);
        QCOMPARE(w.drawingsPanel()->count(), 6);
        QCOMPARE(w.viewport()->markerCount(), 5);
        const QString section = w.drawingGuid(QStringLiteral("Section 1"));
        QVERIFY(!section.isEmpty());

        // Open it in a tab: generated in the background, shown when ready.
        QVERIFY(w.openDrawing(section));
        kimbim::DrawingView* view = w.drawingView(section);
        QVERIFY(view);
        QTRY_VERIFY_WITH_TIMEOUT(view->hasDrawing(), 60000);
        QVERIFY(!view->isStale());
        QVERIFY(view->paperSize().width() > 5); // the wall's 300 mm cut at 1:100 plus margins

        // An edit makes it out of date; regenerating brings it back.
        w.showModelTab();
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 3), QPointF(8, 3)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(view->isStale());
        w.regenerateDrawing(section);
        QTRY_VERIFY_WITH_TIMEOUT(!view->isStale(), 60000);

        // Markers are selectable and deletable like other elements.
        w.viewport()->selectGuids({section});
        w.setSelection({section});
        QVERIFY(w.deleteSelection());
        QCOMPARE(w.drawingsPanel()->count(), 5);
        QVERIFY(!w.drawingView(section)); // its tab closed

        // Slice 15: the level's floor plan opens like any drawing.
        const QString plan = w.drawingGuid(QStringLiteral("Level 1 Floor Plan"));
        QVERIFY(!plan.isEmpty());
        QVERIFY(w.openDrawing(plan));
        QTRY_VERIFY_WITH_TIMEOUT(w.drawingView(plan)->hasDrawing(), 60000);
        w.showModelTab();

        // An opened IFC has no drawings; View > Create elevations adds the missing ones.
        const QString south = w.drawingGuid(QStringLiteral("South Elevation"));
        w.viewport()->selectGuids({south});
        w.setSelection({south});
        QVERIFY(w.deleteSelection());
        action(w, "actionCreateDrawings")->trigger();
        QCOMPARE(w.drawingsPanel()->count(), 5);
        QVERIFY(w.close());
    }

    void sheetsAndPdf()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(6, 0), QPointF(6, 4)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.setProjectInfo(QJsonObject{{"number", "T-1"}, {"name", "Test house"}}));
        const QString number = w.addSheet(QStringLiteral("A3"), QStringLiteral("Plans"));
        QCOMPARE(number, QStringLiteral("A01"));
        QCOMPARE(w.sheetsPanel()->count(), 1);
        QVERIFY(w.placeOnSheet(number, w.drawingGuid(QStringLiteral("Level 1 Floor Plan"))));
        kimbim::DrawingView* sheet = w.sheetView(number);
        QVERIFY(sheet);
        QTRY_VERIFY_WITH_TIMEOUT(sheet->hasDrawing(), 60000);
        QCOMPARE(sheet->paperSize(), QSizeF(420, 297));
        QTemporaryDir dir;
        const QString pdf = dir.filePath(QStringLiteral("A01.pdf"));
        QVERIFY(w.exportSheet(number, pdf));
        QFile file(pdf);
        QVERIFY(file.open(QIODevice::ReadOnly));
        QVERIFY(file.read(5) == "%PDF-");
        QVERIFY(w.close());
    }

    void everydayEditing()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(5, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        QCOMPARE(w.viewport()->elementCount(), 1);
        const QString wall = w.viewport()->guids().first();
        w.setSelection({wall});
        QVERIFY(w.duplicateSelection()); // Ctrl+D
        QCOMPARE(w.viewport()->elementCount(), 2);
        QVERIFY(w.selection() != QStringList{wall}); // the copy is selected
        w.setSelection({wall});
        w.copyToClipboard();
        QVERIFY(w.paste()); // Ctrl+V: in place on the active level
        QCOMPARE(w.viewport()->elementCount(), 3);
        w.setSelection({wall});
        QVERIFY(w.dragFinished(QPointF(2, 0), QPointF(2, 3), 0.01, Qt::ControlModifier)); // Ctrl+drag copies
        QCOMPARE(w.viewport()->elementCount(), 4);
        w.setSelection({wall});
        QVERIFY(w.multiplySelection(QStringLiteral("linear"), {{"dx", 0.0}, {"dy", 6.0}, {"count", 2}}));
        QCOMPARE(w.viewport()->elementCount(), 6);
        w.setSelection({wall});
        w.setTool(kimbim::MainWindow::Tool::Mirror); // Ctrl+M: two clicks; Ctrl on the second copies
        emit w.viewport()->workPointClicked(QPointF(0, -2), 0.01, Qt::NoModifier);
        emit w.viewport()->workPointClicked(QPointF(5, -2), 0.01, Qt::ControlModifier);
        QCOMPARE(w.viewport()->elementCount(), 7);
        w.setSelection({wall});
        QVERIFY(w.offsetSelection(1.0));
        QCOMPARE(w.viewport()->elementCount(), 8);
        QVERIFY(w.close());
    }

    void roomsAndSchedule()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(6, 0), QPointF(6, 4), QPointF(0, 4), QPointF(0, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        QCOMPARE(w.viewport()->elementCount(), 4);
        const int before = w.viewport()->annotationCount();
        w.setTool(kimbim::MainWindow::Tool::Room); // Z: click inside the walls
        emit w.viewport()->workPointClicked(QPointF(20, 20), 0.01, Qt::NoModifier); // outside: nothing
        QCOMPARE(w.viewport()->annotationCount(), before);
        emit w.viewport()->workPointClicked(QPointF(3, 2), 0.01, Qt::NoModifier);
        QCOMPARE(w.viewport()->annotationCount(), before + 1);
        const QString stamp = w.viewport()->annotationTexts().last();
        QVERIFY2(stamp.startsWith(QStringLiteral("Room\n101\n")) && stamp.endsWith(QStringLiteral(" m²")), qPrintable(stamp));
        QVERIFY(action(w, "actionRoomSchedule"));
        QCOMPARE(action(w, "actionRoomTool")->shortcut(), QKeySequence(Qt::Key_Z));
        QVERIFY(w.close());
    }

    void schedulesSelectAndEdit()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(6, 0), QPointF(6, 4), QPointF(0, 4), QPointF(0, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(action(w, "actionSchedules"));
        kimbim::SchedulesDialog* s = w.openSchedules(QStringLiteral("walls"));
        QVERIFY(s && s->objectName() == QLatin1String("schedulesDialog"));
        QCOMPARE(s->currentScheme(), QStringLiteral("walls"));
        QTableWidget* t = s->table();
        QCOMPARE(s->dataRows(), 4);
        QCOMPARE(t->rowCount(), 5); // and the total row
        // The columns: Mark, Name, Type, Level, Length (m), ...; lengths on the axes 6 + 4 + 6 + 4 = 20 m.
        QCOMPARE(t->horizontalHeaderItem(4)->text(), kimbim::SchedulesDialog::translatedLabel(QStringLiteral("Length")) + QStringLiteral(" (m)"));
        QCOMPARE(t->item(4, 4)->text(), QLocale().toString(20.0, 'f', 2));
        // Clicking a row selects its wall in the model.
        t->selectRow(1);
        QCOMPARE(w.selection(), s->guidsOfRow(1));
        QCOMPARE(w.viewport()->selectedGuids(), s->guidsOfRow(1));
        // Editing the Name cell renames the wall in one undo step.
        const QString guid = s->guidsOfRow(1).first();
        QVERIFY(t->item(1, 1)->flags() & Qt::ItemIsEditable);
        QVERIFY(!(t->item(1, 4)->flags() & Qt::ItemIsEditable)); // quantities are computed
        t->item(1, 1)->setText(QStringLiteral("North wall"));
        QString error;
        auto name = [&] {
            return kimbim::PythonEngine::instance().callJson("properties", {guid}, &error).object().value("name").toString();
        };
        QCOMPARE(name(), QStringLiteral("North wall"));
        QTRY_VERIFY(s->dataRows() == 4);
        action(w, "actionUndo")->trigger();
        QVERIFY(name() != QLatin1String("North wall"));
        // Merging identical items: one row for the four walls of one type, with a count column.
        s->mergeBox()->setChecked(true);
        QCOMPARE(s->dataRows(), 1);
        QCOMPARE(s->guidsOfRow(0).size(), 4);
        QCOMPARE(t->item(0, t->columnCount() - 1)->text(), QStringLiteral("4"));
        // The room schedule opens the same window on the rooms scheme.
        action(w, "actionRoomSchedule")->trigger();
        QCOMPARE(s->currentScheme(), QStringLiteral("rooms"));
        QVERIFY(w.close());
    }

    void scheduleFilterSortAndFormat()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(6, 0), QPointF(6, 4), QPointF(0, 4), QPointF(0, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        const QJsonObject length{{"source", "quantity"}, {"name", "length"}};
        const QJsonObject scheme{
            {"name", "Filtered walls"},
            {"classes", QJsonArray{QStringLiteral("IfcWall")}},
            {"fields", QJsonArray{QJsonObject{{"source", "attribute"}, {"name", "Name"}},
                                  QJsonObject{{"source", "quantity"}, {"name", "length"}}}},
            {"filters", QJsonObject{{"op", "and"}, {"rules", QJsonArray{QJsonObject{
                {"field", length}, {"op", "gt"}, {"value", 5.0}}}}}},
            {"sort", QJsonArray{QJsonObject{{"field", length}, {"descending", true}}}},
            {"formatting", QJsonArray{QJsonObject{
                {"field", length},
                {"rules", QJsonArray{QJsonObject{
                    {"op", "gt"}, {"value", 5.0},
                    {"style", QJsonObject{{"fill", "#ffe5e5"}, {"text", "#990000"}, {"bold", true}}}}}}}}},
        };
        QString error;
        const QJsonObject saved = kimbim::PythonEngine::instance().callJson(
            "save_schedule_scheme",
            {QString::fromUtf8(QJsonDocument(scheme).toJson(QJsonDocument::Compact))}, &error).object();
        QVERIFY2(saved.value("ok").toBool(), qPrintable(error));
        kimbim::SchedulesDialog* s = w.openSchedules(QStringLiteral("filtered-walls"));
        QVERIFY(s);
        QCOMPARE(s->dataRows(), 2);
        QTableWidget* t = s->table();
        QCOMPARE(t->rowCount(), 3); // two data rows and the total row
        QCOMPARE(t->item(0, 1)->text(), QLocale().toString(6.0, 'f', 2));
        QCOMPARE(t->item(0, 1)->background().color().name(), QStringLiteral("#ffe5e5"));
        QCOMPARE(t->item(0, 1)->foreground().color().name(), QStringLiteral("#990000"));
        QVERIFY(t->item(0, 1)->font().bold());
        QVERIFY(w.close());
    }

    void scheduleGroupHeadersAndFooters()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(6, 0), QPointF(6, 4), QPointF(0, 4), QPointF(0, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        const QJsonObject type{{"source", "info"}, {"name", "type"}};
        const QJsonObject length{{"source", "quantity"}, {"name", "length"}};
        const QJsonObject scheme{
            {"name", "Grouped walls"},
            {"classes", QJsonArray{QStringLiteral("IfcWall")}},
            {"fields", QJsonArray{QJsonObject{{"source", "info"}, {"name", "type"}},
                                  QJsonObject{{"source", "quantity"}, {"name", "length"}}}},
            {"group_by", QJsonArray{QStringLiteral("info:type")}},
            {"grouping", QJsonObject{{"headers", true}, {"footers", true}, {"totals", true}}},
        };
        QString error;
        const QJsonObject saved = kimbim::PythonEngine::instance().callJson(
            "save_schedule_scheme",
            {QString::fromUtf8(QJsonDocument(scheme).toJson(QJsonDocument::Compact))}, &error).object();
        QVERIFY2(saved.value("ok").toBool(), qPrintable(error));
        kimbim::SchedulesDialog* s = w.openSchedules(QStringLiteral("grouped-walls"));
        QVERIFY(s);
        s->mergeBox()->setChecked(true);
        QTRY_COMPARE(s->dataRows(), 1);
        QTableWidget* t = s->table();
        QCOMPARE(t->rowCount(), 4); // group header, data row, group footer and the total row
        QVERIFY(s->guidsOfRow(0).isEmpty());
        QCOMPARE(s->guidsOfRow(1).size(), 4);
        QVERIFY(s->guidsOfRow(2).isEmpty());
        QVERIFY(!(t->item(0, 0)->flags() & Qt::ItemIsSelectable));
        QVERIFY(t->item(0, 0)->font().bold());
        QCOMPARE(t->item(2, 1)->text(), QLocale().toString(20.0, 'f', 2)); // footer sums the group's lengths
        QVERIFY(w.close());
    }

    void scheduleSchemeDialogRoundTrips()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QJsonObject length{{"source", "quantity"}, {"name", "length"}};
        const QJsonObject scheme{
            {"name", "Round trip"},
            {"classes", QJsonArray{QStringLiteral("IfcWall")}},
            {"fields", QJsonArray{QJsonObject{{"source", "quantity"}, {"name", "length"}}}},
            {"filters", QJsonObject{{"op", "and"}, {"rules", QJsonArray{QJsonObject{
                {"field", length}, {"op", "gt"}, {"value", 1.0}}}}}},
            {"sort", QJsonArray{QJsonObject{{"field", length}, {"descending", true}}}},
            {"grouping", QJsonObject{{"headers", true}, {"footers", false}, {"totals", true}}},
            {"formatting", QJsonArray{QJsonObject{
                {"field", length},
                {"rules", QJsonArray{QJsonObject{
                    {"op", "gt"}, {"value", 2.0},
                    {"style", QJsonObject{{"fill", "#e5ffe5"}, {"text", ""}, {"bold", false}}}}}}}}},
        };
        kimbim::ScheduleSchemeDialog dialog(scheme);
        const QJsonObject out = dialog.scheme();
        QVERIFY(out.value("filters") == scheme.value("filters"));
        QVERIFY(out.value("sort") == scheme.value("sort"));
        QVERIFY(out.value("grouping") == scheme.value("grouping"));
        QVERIFY(out.value("formatting") == scheme.value("formatting"));
        QVERIFY(w.close());
    }

    void wallCurveAndStraighten()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(action(w, "actionCurveWall"));
        QVERIFY(action(w, "actionStraightenWall"));
        auto& py = kimbim::PythonEngine::instance();
        QString error;
        const QJsonObject types = py.callJson("wall_types", {}, &error).object();
        QVERIFY2(types.value("types").isArray(), qPrintable(error));
        const QString type = types.value("types").toArray().first().toObject().value("guid").toString();
        const QJsonObject made = py.callJson("create_wall",
            {w.levelsBar()->activeStorey(), type, QStringLiteral("0"), QStringLiteral("0"),
             QStringLiteral("5"), QStringLiteral("0"), QStringLiteral("3.0")}, &error).object();
        QVERIFY2(made.value("ok").toBool(), qPrintable(error));
        const QJsonObject curved = py.callJson("curve_wall",
            {made.value("guid").toString(), QStringLiteral("10"), QStringLiteral("left")}, &error).object();
        QVERIFY2(curved.value("ok").toBool(), qPrintable(error));
        QVERIFY(curved.value("sagitta").toDouble() > 0);
        const QJsonObject straight = py.callJson("straighten_wall",
            {curved.value("guid").toString()}, &error).object();
        QVERIFY2(straight.value("ok").toBool(), qPrintable(error));
        QVERIFY(straight.value("guid").toString() != curved.value("guid").toString());
        QVERIFY(w.close());
    }

    void selected2DConvertsToWalls()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(action(w, "actionConvert2D"));
        auto& py = kimbim::PythonEngine::instance();
        QString error;
        const QJsonObject ws = py.callJson("create_worksheet", {QStringLiteral("Free lines")}, &error).object();
        QVERIFY2(ws.value("ok").toBool(), qPrintable(error));
        const QString guid = ws.value("guid").toString();
        const QString line = py.callJson("add_drafting",
            {guid, QStringLiteral("line"), QStringLiteral("[[0,0],[3,0]]")}, &error).object().value("guid").toString();
        const QString poly = py.callJson("add_drafting",
            {guid, QStringLiteral("polyline"), QStringLiteral("[[3,0],[3,2],[0,2],[0,0]]"),
             QStringLiteral("{\"closed\":true}")}, &error).object().value("guid").toString();
        QVERIFY(!line.isEmpty() && !poly.isEmpty());
        const QStringList guids{line, poly};
        const QJsonObject converted = py.callJson("convert_shapes",
            {QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(guids)).toJson(QJsonDocument::Compact)),
             w.levelsBar()->activeStorey(), QStringLiteral("walls"), QStringLiteral("3.0")}, &error).object();
        QVERIFY2(converted.value("ok").toBool(), qPrintable(error));
        QCOMPARE(converted.value("count").toInt(), 5);
        QVERIFY(w.close());
    }

    void verticalSketchViewAndPanel()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString target = w.levelsBar()->activeStorey();
        auto& py = kimbim::PythonEngine::instance();
        QString error;
        const QJsonObject sketch = py.callJson("create_sketch",
            {QStringLiteral("Vertical face"), QStringLiteral("1.0"), QStringLiteral("face"),
             QStringLiteral("[1,0,0]"), QStringLiteral("[0,0,1]")}, &error).object();
        QVERIFY2(sketch.value("ok").toBool(), qPrintable(error));
        const QString guid = sketch.value("guid").toString();
        const QJsonObject shape = py.callJson("add_drafting",
            {guid, QStringLiteral("polyline"), QStringLiteral("[[0,0],[2,0],[2,1],[0,1]]"),
             QStringLiteral("{\"closed\":true}")}, &error).object();
        QVERIFY2(shape.value("ok").toBool(), qPrintable(error));
        const QJsonObject storeys = py.callJson("storeys", {}, &error).object();
        w.levelsBar()->setStoreys(storeys.value("storeys").toArray());
        w.levelsBar()->setActive(guid);
        kimbim::Viewport* view = w.openPlanTab(guid);
        QVERIFY(view && view->isSketchView());
        QVERIFY(std::abs(view->workPlaneNormal().X() - 1.0) < 1e-9);
        QVERIFY(view->annotationCount() >= 1); // the plane's drawing is shown in the aligned view
        const QJsonObject converted = py.callJson("convert_shapes",
            {QString::fromUtf8(QJsonDocument(QJsonArray{shape.value("guid")}).toJson(QJsonDocument::Compact)),
             target, QStringLiteral("slab")}, &error).object();
        QVERIFY2(converted.value("ok").toBool(), qPrintable(error));
        QCOMPARE(converted.value("count").toInt(), 1);
        QVERIFY(w.close());
    }

    void sketchesOnAWorksheetConvertToWalls()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(action(w, "actionNewSketch"));
        QVERIFY(action(w, "actionConvertSketch"));
        QVERIFY(action(w, "actionWorkPlanes"));
        QVERIFY(action(w, "actionPickLines"));
        QVERIFY(action(w, "actionModelLine"));
        QVERIFY(action(w, "actionMatchline"));
        QVERIFY(action(w, "actionNewLegendView"));
        QVERIFY(action(w, "actionPlaceLegendView"));
        QVERIFY(action(w, "actionAnnotationCrop"));
        QVERIFY(action(w, "actionScopeBoxes"));
        QVERIFY(action(w, "actionExportGbxml"));
        QVERIFY(action(w, "actionImportGbxml"));
        QVERIFY(action(w, "actionExportCobie"));
        QVERIFY(action(w, "actionValidateCobie"));
        QVERIFY(action(w, "actionExportSaf"));
        QVERIFY(action(w, "actionImportSaf"));
        QVERIFY(action(w, "actionMepFittingLoss"));
        QVERIFY(action(w, "actionSprinklerHead"));
        QVERIFY(action(w, "actionSprinklerDemand"));
        QVERIFY(action(w, "actionSprinklerNetwork"));
        QVERIFY(action(w, "actionMepSpace"));
        QVERIFY(action(w, "actionMepZones"));
        QVERIFY(action(w, "actionFlexRun"));
        QVERIFY(action(w, "actionParcels"));
        QVERIFY(action(w, "actionSitePlan"));
        QVERIFY(action(w, "actionSubregions"));
        QVERIFY(action(w, "actionGradeToPoint"));
        QVERIFY(action(w, "actionGradeToLine"));
        QVERIFY(action(w, "actionSlopeArrow"));
        QVERIFY(action(w, "actionImportResults"));
        QVERIFY(action(w, "actionViewFilters"));
        QVERIFY(action(w, "actionCreateAssembly"));
        QVERIFY(action(w, "actionAssemblies"));
        QVERIFY(action(w, "actionDivideParts"));
        QVERIFY(action(w, "actionMergeParts"));
        QVERIFY(action(w, "actionToggleParts"));
        QVERIFY(action(w, "actionKeySchedules"));
        QVERIFY(action(w, "actionAreaBoundaries"));
        QVERIFY(action(w, "actionWallFromFace"));
        QVERIFY(action(w, "actionCurtainFromFace"));
        QVERIFY(action(w, "actionSlabFromFace"));
        QVERIFY(action(w, "actionRoofFromFace"));
        QVERIFY(action(w, "actionPaintFace"));
        QVERIFY(action(w, "actionSplitFace"));
        QVERIFY(action(w, "actionUpdateSketch"));
        auto& py = kimbim::PythonEngine::instance();
        QString error;
        const QJsonObject made = py.callJson("create_sketch",
            {QStringLiteral("Sketch A"), QStringLiteral("0"), QStringLiteral("level")}, &error).object();
        QVERIFY2(made.value("ok").toBool(), qPrintable(error));
        const QString guid = made.value("guid").toString();
        QVERIFY(py.callJson("add_drafting",
            {guid, QStringLiteral("line"), QStringLiteral("[[0,0],[4,0]]")}, &error).object().value("ok").toBool());
        QVERIFY(py.callJson("add_drafting",
            {guid, QStringLiteral("polyline"), QStringLiteral("[[4,0],[4,3],[0,3],[0,0]]"),
             QStringLiteral("{\"closed\":true}")}, &error).object().value("ok").toBool());
        const QJsonObject converted = py.callJson("convert_sketch",
            {guid, w.levelsBar()->activeStorey(), QStringLiteral("walls"), QStringLiteral("3.0")}, &error).object();
        QVERIFY2(converted.value("ok").toBool(), qPrintable(error));
        QCOMPARE(converted.value("count").toInt(), 5);
        QVERIFY(converted.value("created").toArray().size() == 5);
        // One undo removes all five walls; the sketch remains.
        action(w, "actionUndo")->trigger();
        const QJsonObject sketches = py.callJson("sketches", {}, &error).object();
        QVERIFY2(sketches.value("ok").toBool(), qPrintable(error));
        QCOMPARE(sketches.value("sketches").toArray().size(), 1);
        QVERIFY(w.close());
    }

    void roofsAndTrimToRoof()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->setTolerance(0.05);
        for (const QPointF& p : {QPointF(0, 0), QPointF(6, 0), QPointF(6, 4), QPointF(0, 4), QPointF(0, 0)})
            w.wallTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        const QStringList walls = w.viewport()->guids();
        QCOMPARE(walls.size(), 4);
        w.setTool(kimbim::MainWindow::Tool::Roof); // Shift+R: the eaves outline, like a slab
        w.setRoofKind(QStringLiteral("hip"), 35.0);
        w.polygonTool()->setTolerance(0.01);
        for (const QPointF& p : {QPointF(-0.5, -0.5), QPointF(6.5, -0.5), QPointF(6.5, 4.5), QPointF(-0.5, 4.5), QPointF(-0.5, -0.5)})
            w.polygonTool()->click(p);
        w.setTool(kimbim::MainWindow::Tool::None);
        QCOMPARE(w.viewport()->elementCount(), 5);
        QString roof;
        for (const QString& g : w.viewport()->guids())
            if (w.viewport()->typeOf(g) == QLatin1String("IfcRoof"))
                roof = g;
        QVERIFY(!roof.isEmpty());
        QVERIFY(!w.trimWallsToRoof(walls)); // no roof selected
        QVERIFY(w.trimWallsToRoof(QStringList(walls) << roof));
        QVERIFY(w.releaseWallsFromRoof(walls));
        QCOMPARE(action(w, "actionRoofTool")->shortcut(), QKeySequence(Qt::SHIFT | Qt::Key_R));
        QVERIFY(w.close());
    }

    void shortcutsAreTheDocumentedOnes()
    {
        kimbim::MainWindow w0(nullptr, true);
        QCOMPARE(action(w0, "actionDuplicate")->shortcut(), QKeySequence(Qt::CTRL | Qt::Key_D));
        QCOMPARE(action(w0, "actionMirror")->shortcut(), QKeySequence(Qt::CTRL | Qt::Key_M));
        QCOMPARE(action(w0, "actionMultiply")->shortcut(), QKeySequence(Qt::CTRL | Qt::Key_U));
        QCOMPARE(action(w0, "actionCopy")->shortcut(), QKeySequence(QKeySequence::Copy));
        kimbim::MainWindow w(nullptr, true);
        QCOMPARE(action(w, "actionSectionTool")->shortcut(), QKeySequence(Qt::Key_V));
        QCOMPARE(action(w, "actionLeaderTool")->shortcut(), QKeySequence(Qt::SHIFT | Qt::Key_A));
        QCOMPARE(action(w, "actionElevationTool")->shortcut(), QKeySequence(Qt::SHIFT | Qt::Key_V));
        QCOMPARE(action(w, "actionHideSelected")->shortcut(), QKeySequence(Qt::Key_H));
        QCOMPARE(action(w, "actionIsolateSelected")->shortcut(), QKeySequence(Qt::Key_I));
        QCOMPARE(action(w, "actionShowAll")->shortcut(), QKeySequence(Qt::SHIFT | Qt::Key_H));
        QCOMPARE(action(w, "actionUndo")->shortcut(), QKeySequence(QKeySequence::Undo));
        QCOMPARE(action(w, "actionSave")->shortcut(), QKeySequence(QKeySequence::Save));
        QCOMPARE(action(w, "actionDelete")->shortcut(), QKeySequence(QKeySequence::Delete));
        QCOMPARE(action(w, "actionNewProject")->shortcut(), QKeySequence(QKeySequence::New));
        QCOMPARE(action(w, "actionPlanView")->shortcut(), QKeySequence(Qt::Key_P));
        QCOMPARE(action(w, "actionLinesOnly")->shortcut(), QKeySequence(Qt::Key_L));
        QCOMPARE(action(w, "actionSlabTool")->shortcut(), QKeySequence(Qt::Key_S));
        QCOMPARE(action(w, "actionDoorTool")->shortcut(), QKeySequence(Qt::Key_D));
        QCOMPARE(action(w, "actionWindowTool")->shortcut(), QKeySequence(Qt::Key_N));
        QCOMPARE(action(w, "actionColumnTool")->shortcut(), QKeySequence(Qt::Key_K));
        QCOMPARE(action(w, "actionBeamTool")->shortcut(), QKeySequence(Qt::Key_J));
        QCOMPARE(action(w, "actionGridTool")->shortcut(), QKeySequence(Qt::Key_G));
        QCOMPARE(action(w, "actionMoveTool")->shortcut(), QKeySequence(Qt::Key_M));
        QCOMPARE(action(w, "actionRotateTool")->shortcut(), QKeySequence(Qt::Key_R));
        QCOMPARE(action(w, "actionStretchTool")->shortcut(), QKeySequence(Qt::Key_E));
        QCOMPARE(action(w, "actionStairTool")->shortcut(), QKeySequence(Qt::Key_T));
        QCOMPARE(action(w, "actionPlaceModelTool")->shortcut(), QKeySequence(Qt::Key_U));
        QCOMPARE(action(w, "actionTextTool")->shortcut(), QKeySequence(Qt::Key_A));
        QCOMPARE(action(w, "actionDimensionTool")->shortcut(), QKeySequence(Qt::Key_Q));
        QCOMPARE(action(w, "actionMarkTool")->shortcut(), QKeySequence(Qt::Key_X));
        QCOMPARE(action(w, "actionSlabOpeningTool")->shortcut(), QKeySequence(Qt::Key_O));
        QCOMPARE(action(w, "actionSaveVersion")->shortcut(), QKeySequence(Qt::CTRL | Qt::ALT | Qt::Key_S));
        QVERIFY(action(w, "actionLinesOnly")->isCheckable());
    }

    // D92: Save version is also in the File menu; the title bar controls are preferences.
    void saveVersionIsAlsoInTheFileMenu()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QAction* a = action(w, "actionSaveVersionFile");
        QVERIFY(a->shortcut().isEmpty()); // the shortcut stays on the Versions menu's action
        QMenu* file = w.findChild<QMenu*>(QStringLiteral("fileMenu"));
        QVERIFY(file && file->actions().contains(a));
        QVERIFY(w.close());
    }

    // D72: new views follow the "new_views" preference.
    void newViewsFollowThePreference()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QCOMPARE(w.newViewPlacement(), kimbim::DockLayout::Placement::AfterCurrent);
        w.preferences().setValue("new_views", "window");
        QCOMPARE(w.newViewPlacement(), kimbim::DockLayout::Placement::Floating);
        w.openPlanTab(w.levelsBar()->activeStorey());
        const QString key = QStringLiteral("plan:") + w.levelsBar()->activeStorey();
        QVERIFY(w.dockLayout()->manager()->findDockWidget(key)->isFloating());
        QVERIFY(w.close());
    }

    // D72: a new project saved as .nic, edited, saved (no version), reopened; Save version packs too.
    void nicFileFlow()
    {
        QTemporaryDir tmp;
        const QString nic = tmp.filePath(QStringLiteral("Casa ñ.nic"));
        {
            kimbim::MainWindow w(nullptr, /*quiet=*/true);
            QVERIFY(w.newProject());
            w.setTool(kimbim::MainWindow::Tool::Wall);
            w.wallTool()->click({0, 0});
            w.wallTool()->click({5, 0});
            w.wallTool()->finish();
            w.setTool(kimbim::MainWindow::Tool::None);
            QVERIFY(w.saveAs(nic));
            QVERIFY(QFile::exists(nic) && QFile::exists(nic + ".lock"));
            QVERIFY(w.windowTitle().contains(QStringLiteral("Casa ñ.nic")));
            QCOMPARE(w.history().size(), 1);
            w.setSelection(w.viewport()->guids());
            QVERIFY(w.applyName(QStringLiteral("Muro")));
            QVERIFY(w.save());
            QVERIFY(!w.isDirty() && w.hasUnversionedWork());
            QCOMPARE(w.history().size(), 1);
            QVERIFY(w.saveVersion(QStringLiteral("Named the wall")));
            QVERIFY(!w.hasUnversionedWork());
            QVERIFY(w.close());
        }
        QVERIFY(!QFile::exists(nic + ".lock"));
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.openPath(nic));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(w.viewport()->elementCount(), 1);
        QCOMPARE(w.history().size(), 2);
        QCOMPARE(w.preferences().recent().first(), QDir::toNativeSeparators(nic));
        QVERIFY(w.close());
    }

    // D72: opening an IFC makes a .nic beside it (default) or edits the IFC (preference).
    void openingAnIfcFollowsThePreference()
    {
        QTemporaryDir tmp;
        const QString ifc = tmp.filePath(QStringLiteral("House.ifc"));
        {
            kimbim::MainWindow w(nullptr, /*quiet=*/true);
            QVERIFY(w.newProject());
            QVERIFY(w.exportIfc(ifc));
            QVERIFY(w.close());
        }
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.openPath(ifc));
        QVERIFY(loaded.wait(60000));
        QVERIFY(QFile::exists(tmp.filePath(QStringLiteral("House.nic"))));
        QCOMPARE(w.documentState().value("mode").toString(), QString("nic"));
        w.preferences().setValue("open_ifc", "edit_ifc");
        QVERIFY(w.openPath(ifc));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(w.documentState().value("mode").toString(), QString("plain"));
        QCOMPARE(w.documentState().value("name").toString(), QString("House.ifc"));
        QVERIFY(w.close());
    }

    // Making a .nic from a large IFC takes minutes with the Python decomposer (the Clinic: ~6 min):
    // it runs on a worker thread so the window keeps repainting meanwhile.
    void makingANicKeepsTheWindowResponsive()
    {
        QTemporaryDir tmp;
        const QString ifc = tmp.filePath(QStringLiteral("House.ifc"));
        {
            kimbim::MainWindow w(nullptr, /*quiet=*/true);
            QVERIFY(w.newProject());
            QVERIFY(w.exportIfc(ifc));
            QVERIFY(w.close());
        }
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        bool ranMeanwhile = false;
        QTimer::singleShot(0, &w, [&] { ranMeanwhile = true; }); // runs only if openPath turns the event loop
        QVERIFY(w.openPath(ifc));
        QVERIFY(ranMeanwhile);
        QVERIFY(loaded.wait(60000));
        QVERIFY(QFile::exists(tmp.filePath(QStringLiteral("House.nic"))));
        QCOMPARE(w.documentState().value("mode").toString(), QString("nic"));
        QVERIFY(w.close());
    }

    // A large IFC asks first: make a .nic (minutes), edit the IFC directly, or cancel. Small files, a
    // .nic already beside it and the "edit the IFC directly" preference don't ask.
    void aLargeIfcAsksBeforeMakingANic()
    {
        QTemporaryDir tmp;
        const QString ifc = tmp.filePath(QStringLiteral("House.ifc"));
        const QString nic = tmp.filePath(QStringLiteral("House.nic"));
        {
            kimbim::MainWindow w(nullptr, /*quiet=*/true);
            QVERIFY(w.newProject());
            QVERIFY(w.exportIfc(ifc));
            QVERIFY(w.close());
        }
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        int asked = 0;
        auto answer = kimbim::MainWindow::LargeIfc::Cancel;
        w.setLargeIfcAnswer([&](const QString& file, double mb) {
            ++asked;
            [&] { QCOMPARE(file, QString("House.ifc")); QVERIFY(mb > 0.0); }();
            return answer;
        });

        // below the limit (default 5 MB): no question, a .nic as the preference says
        QVERIFY(w.openPath(ifc));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(asked, 0);
        QVERIFY(QFile::exists(nic));
        QVERIFY(w.closeDocument());
        QVERIFY(QFile::remove(nic));

        w.preferences().setValue("large_ifc_mb", 0.001); // House.ifc is larger than 1 kB
        // Cancel: nothing opens, no .nic
        QVERIFY(!w.openPath(ifc));
        QCOMPARE(asked, 1);
        QVERIFY(!QFile::exists(nic));

        // Edit the IFC directly: opens at once as a plain IFC
        answer = kimbim::MainWindow::LargeIfc::EditIfc;
        QVERIFY(w.openPath(ifc));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(asked, 2);
        QVERIFY(!QFile::exists(nic));
        QCOMPARE(w.documentState().value("mode").toString(), QString("plain"));

        // Make a .nic
        answer = kimbim::MainWindow::LargeIfc::MakeNic;
        QVERIFY(w.openPath(ifc));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(asked, 3);
        QCOMPARE(w.documentState().value("mode").toString(), QString("nic"));

        // the .nic beside it now exists: opening the IFC offers it, no conversion question
        QVERIFY(w.openPath(ifc));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(asked, 3);

        // the "edit the IFC directly" preference doesn't ask
        w.preferences().setValue("open_ifc", "edit_ifc");
        QVERIFY(w.openPath(ifc));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(asked, 3);
        QCOMPARE(w.documentState().value("mode").toString(), QString("plain"));

        // 0 turns the question off
        QVERIFY(w.closeDocument());
        QVERIFY(QFile::remove(nic));
        w.preferences().setValue("open_ifc", "make_nic");
        w.preferences().setValue("large_ifc_mb", 0);
        QVERIFY(w.openPath(ifc));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(asked, 3);
        QVERIFY(QFile::exists(nic));
        QVERIFY(w.close());
    }

    // Draws one wall with the wall tool; returns its GlobalId.
    static QString drawWall(kimbim::MainWindow& w, QPointF a = QPointF(0, 0), QPointF b = QPointF(4, 0))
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

    // D73: picking a purpose restyles the views.
    void purposesRestyleTheViews()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString wall = drawWall(w);
        QVERIFY(!wall.isEmpty());
        QVERIFY(w.setPurpose(QStringLiteral("Permit")));
        const kimbim::ElementStyle* s = w.viewport()->graphics().styleOf(wall);
        QVERIFY(s);
        QCOMPARE(s->projection.color, QColor("#000000"));
        QCOMPARE(w.viewport()->graphics().purpose(), QString("Permit"));
        QVERIFY(w.isWindowModified()); // the purpose is a project setting: Ctrl+S saves it
        QVERIFY(w.setPurpose(QStringLiteral("Working")));
        QCOMPARE(w.viewport()->graphics().styleOf(wall)->projection.color, QColor("#8a6a4a"));
        QVERIFY(!w.setPurpose(QStringLiteral("Nope")));
    }

    // D74: renovation status from the Model menu and Properties; the status for new elements.
    void renovationStatusFromMenuAndForNewElements()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString wall = drawWall(w);
        QVERIFY(!wall.isEmpty());
        w.setSelection({wall});
        QCOMPARE(w.propertiesPanel()->statusCombo()->currentData().toString(), QStringLiteral("new"));
        auto* menu = w.findChild<QMenu*>(QStringLiteral("renovationMenu"));
        QVERIFY(menu);
        QCOMPARE(menu->actions().size(), 7); // 5 statuses, a separator, "Mark unmarked elements as"
        menu->actions().at(1)->trigger();     // To be demolished
        QCOMPARE(w.propertiesPanel()->statusCombo()->currentData().toString(), QStringLiteral("demolish"));
        QVERIFY(w.setPurpose(QStringLiteral("New construction")));
        QVERIFY(w.viewport()->graphics().isHidden(wall)); // demolished: hidden in the new plan
        w.viewport()->showAll();
        QVERIFY(w.viewport()->isElementHidden(wall));
        QVERIFY(w.setPurpose(QStringLiteral("Working")));
        QVERIFY(w.setStatusForNew(QStringLiteral("existing")));
        auto* forNew = w.findChild<QComboBox*>(QStringLiteral("statusForNew"));
        QVERIFY(forNew);
        QCOMPARE(forNew->currentData().toString(), QStringLiteral("existing"));
        const QString second = drawWall(w, QPointF(0, 3), QPointF(4, 3));
        w.setSelection({second});
        QCOMPARE(w.propertiesPanel()->statusCombo()->currentData().toString(), QStringLiteral("existing"));
        QVERIFY(w.setRenovationStatus(QStringLiteral("new")));
        QCOMPARE(w.propertiesPanel()->statusCombo()->currentData().toString(), QStringLiteral("new"));
    }

    // D74 (owner request): opening an IFC with unmarked elements offers to mark them, in one undo step.
    void openingAnIfcOffersToMarkUnmarkedElements()
    {
        QTemporaryDir dir;
        const QString path = dir.filePath(QStringLiteral("survey.ifc"));
        QString error;
        QVERIFY(kimbim::PythonEngine::instance().start(&error));
        QVERIFY(kimbim::PythonEngine::instance().callJson("_write_unmarked_model", {path}).object().value("ok").toBool());
        {
            kimbim::MainWindow w(nullptr, /*quiet=*/true);
            w.preferences().setValue(QStringLiteral("open_ifc"), QStringLiteral("edit_ifc"));
            w.setImportStatusAnswer(QStringLiteral("existing"));
            QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
            QVERIFY(w.openIfc(path));
            QVERIFY(done.wait(60000));
            auto count = [] {
                return kimbim::PythonEngine::instance().callJson("unmarked", {}).object().value("count").toInt();
            };
            QTRY_COMPARE(count(), 0);
            QVERIFY(kimbim::PythonEngine::instance().callJson("undo", {}).object().value("ok").toBool()); // one step
            QCOMPARE(count(), 2);
        }
        {
            kimbim::MainWindow w(nullptr, /*quiet=*/true);
            w.preferences().setValue(QStringLiteral("open_ifc"), QStringLiteral("edit_ifc"));
            w.setImportStatusAnswer(QString()); // leave them
            QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
            QVERIFY(w.openIfc(path));
            QVERIFY(done.wait(60000));
            QCoreApplication::processEvents();
            QCOMPARE(kimbim::PythonEngine::instance().callJson("unmarked", {}).object().value("count").toInt(), 2);
        }
    }

    // D74: the purpose popup's renovation filter; customizing keeps it unless given.
    void purposePopupSetsTheRenovationFilter()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(w.setPurpose(QStringLiteral("Demolition")));
        QVERIFY(w.customizePurpose(QStringLiteral("Permit"), QStringLiteral("Architectural"), QStringLiteral("None"), QString()));
        auto purposes = [] {
            return kimbim::PythonEngine::instance().callJson("graphics_tables", {}).object()
                .value("tables").toObject().value("purposes").toObject();
        };
        QCOMPARE(purposes().value("Demolition (modified)").toObject().value("renovation").toString(), QString("Demolition plan"));
        QVERIFY(w.customizePurpose(QStringLiteral("Permit"), QStringLiteral("Architectural"), QStringLiteral("None"), QString(),
            QStringLiteral("New plan")));
        QCOMPARE(purposes().value("Demolition (modified)").toObject().value("renovation").toString(), QString("New plan"));
    }

    // D73: elements drawn after switching purpose get the purpose's style.
    void newElementsGetThePurposeStyle()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(w.setPurpose(QStringLiteral("Permit")));
        const QString wall = drawWall(w);
        QVERIFY(w.viewport()->graphics().styleOf(wall));
        QCOMPARE(w.viewport()->graphics().styleOf(wall)->cut.color, QColor("#000000"));
    }

    // D73: hidden kinds can't be selected and Show all doesn't reveal them.
    void hiddenKindsAreNotSelectableAndSurviveShowAll()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString wall = drawWall(w);
        QVERIFY(w.setGraphics(QStringLiteral(R"({"visibility_sets": {"Everything": {"hidden_kinds": [], "rules": []},
            "No walls": {"hidden_kinds": ["walls"], "rules": []}},
            "purposes": {"Working": {"pen_set": "Working", "visibility": "Everything", "overrides": "None", "layers": null},
                         "NW": {"pen_set": "Working", "visibility": "No walls", "overrides": "None", "layers": null}}})")));
        w.viewport()->selectGuids({wall});
        QCOMPARE(w.viewport()->selectedGuids(), QStringList{wall});
        QVERIFY(w.setPurpose(QStringLiteral("NW")));
        QVERIFY(w.viewport()->graphics().isHidden(wall));
        QVERIFY(w.viewport()->selectedGuids().isEmpty()); // hiding deselects
        w.viewport()->selectGuids({wall});
        QVERIFY(w.viewport()->selectedGuids().isEmpty());
        w.viewport()->showAll();
        QVERIFY(w.viewport()->isElementHidden(wall));
        QVERIFY(w.setPurpose(QStringLiteral("Working")));
        QVERIFY(!w.viewport()->isElementHidden(wall));
    }

    // D73: the bottom bar's pen button shows the current pen; picking one sets it, and selected
    // annotations take it.
    void thePenButtonShowsAndSetsTheCurrentPen()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        auto* pen = w.findChild<QToolButton*>(QStringLiteral("penButton"));
        QVERIFY(pen && pen->isEnabled());
        QVERIFY(pen->text().startsWith(QStringLiteral("23")));
        const QString l1 = w.levelsBar()->activeStorey();
        QVERIFY(w.addAnnotation(QStringLiteral("text"), {QPointF(1, 1)}, QStringLiteral("Hello")));
        const QString note = w.viewport()->annotationGuids().value(0);
        w.viewport()->selectGuids({note});
        QVERIFY(w.setCurrentPen(26));
        QVERIFY(pen->text().startsWith(QStringLiteral("26")));
        QCOMPARE(w.projectSettings().value("current_pen").toInt(), 26);
        const QJsonObject r = kimbim::PythonEngine::instance().callJson("annotations", {l1}).object();
        QCOMPARE(r.value("annotations").toArray().at(0).toObject().value("pen").toInt(), 26);
        QVERIFY(!w.setCurrentPen(0));
    }

    // D73: the Graphics menu opens the editors.
    void theGraphicsMenuHasTheEditors()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        for (const char* name : {"actionPenSets", "actionLineTypes", "actionElementStyles", "actionVisibilitySets",
                 "actionOverrides", "actionLayerCombinations", "actionPurposes"})
            QVERIFY2(action(w, name) && action(w, name)->isEnabled(), name);
    }

    // D73: the bottom bar switches purpose; a purpose with a layer combination applies it.
    void theBottomBarSwitchesPurposeAndAppliesItsLayers()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        const QString layer = QStringLiteral("A-Furniture");
        QVERIFY(w.setGraphics(QStringLiteral(R"({"layer_combinations": {"Hide": {"hidden": ["A-Furniture"], "locked": []}},
            "purposes": {"Working": {"pen_set": "Working", "visibility": "Everything", "overrides": "None", "layers": null},
                         "Hide": {"pen_set": "Permit", "visibility": "Everything", "overrides": "None", "layers": "Hide"}}})")));
        auto* combo = w.findChild<QComboBox*>(QStringLiteral("purpose"));
        QVERIFY(combo);
        QCOMPARE(combo->count(), 2);
        QCOMPARE(combo->currentText(), QString("Working"));
        combo->setCurrentText(QStringLiteral("Hide"));
        QCOMPARE(w.viewport()->graphics().purpose(), QString("Hide"));
        QVERIFY(w.hiddenLayers().contains(layer));
        QVERIFY(w.findChild<QToolButton*>(QStringLiteral("graphicsButton")));
    }

    // D73: changing a built-in purpose's pieces makes a "(modified)" copy; the built-in stays.
    void customizingABuiltInPurposeCopiesIt()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(w.setPurpose(QStringLiteral("Permit")));
        QVERIFY(w.customizePurpose(QStringLiteral("Permit"), QStringLiteral("No furniture"), QStringLiteral("None"), QString()));
        QCOMPARE(w.viewport()->graphics().purpose(), QString("Permit (modified)"));
        const QJsonObject tables = kimbim::PythonEngine::instance().callJson("graphics_tables", {}).object()
                                       .value("tables").toObject();
        QCOMPARE(tables.value("purposes").toObject().value("Permit").toObject().value("visibility").toString(), QString("Architectural"));
        QCOMPARE(tables.value("purposes").toObject().value("Permit (modified)").toObject().value("visibility").toString(), QString("No furniture"));
        // a purpose already customised is changed in place
        QVERIFY(w.customizePurpose(QStringLiteral("Working"), QStringLiteral("No furniture"), QStringLiteral("None"), QString()));
        QCOMPARE(w.viewport()->graphics().purpose(), QString("Permit (modified)"));
    }

    void viewsRememberTheirPurpose()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(w.setPurpose(QStringLiteral("Permit")));
        QVERIFY(w.saveView(QStringLiteral("Permit plan")));
        QVERIFY(w.setPurpose(QStringLiteral("Working")));
        QVERIFY(w.applyView(QStringLiteral("Permit plan")));
        QCOMPARE(w.viewport()->graphics().purpose(), QString("Permit"));
    }

    void sheetsPrintWithTheirPurpose()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        drawWall(w);
        auto& py = kimbim::PythonEngine::instance();
        QVERIFY(py.callJson("create_drawings", {}).object().value("ok").toBool());
        const QString number = py.callJson("add_sheet", {QStringLiteral("A3"), QStringLiteral("Plan")}).object().value("number").toString();
        QString plan;
        for (const auto& d : py.callJson("drawings", {}).object().value("drawings").toArray())
            if (d.toObject().value("kind").toString() == QLatin1String("plan"))
                plan = d.toObject().value("guid").toString();
        QVERIFY(py.callJson("place_drawing", {number, plan, "-1", "-1", "100"}).object().value("ok").toBool());
        QVERIFY(py.callJson("sheet_svg", {number}).object().value("svg").toString().contains("#5a3a22")); // Working
        QVERIFY(w.setSheetPurpose(number, QStringLiteral("Permit")));
        QVERIFY(!py.callJson("sheet_svg", {number}).object().value("svg").toString().contains("#5a3a22"));
        QVERIFY(w.isWindowModified());
    }

    void trueLineWeightsAreAPreference()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(!w.preferences().trueLineWeights());
        auto* toggle = action(w, "actionTrueLineWeights");
        QVERIFY(toggle && toggle->isCheckable() && !toggle->isChecked());
        toggle->trigger();
        QVERIFY(w.preferences().trueLineWeights());
        QVERIFY(w.viewport()->scene()->trueWeights);
        toggle->trigger();
        QVERIFY(!w.preferences().trueLineWeights());
    }

    // D72: someone else's lock opens the file read-only (quiet mode answers "read-only").
    void aLockedNicOpensReadOnly()
    {
        QTemporaryDir tmp;
        const QString nic = tmp.filePath(QStringLiteral("a.nic"));
        {
            kimbim::MainWindow w(nullptr, /*quiet=*/true);
            QVERIFY(w.newProject());
            QVERIFY(w.saveAs(nic));
            QVERIFY(w.close());
        }
        QFile lock(nic + ".lock");
        QVERIFY(lock.open(QIODevice::WriteOnly));
        lock.write(R"({"user": "Ana", "account": "ana", "machine": "OTHER-PC", "pid": 4, "since": "2026-10-08T10:42"})");
        lock.close();
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.openPath(nic));
        QVERIFY(loaded.wait(60000));
        QVERIFY(w.documentState().value("read_only").toBool());
        QVERIFY(w.windowTitle().contains(QStringLiteral("read-only")));
        QVERIFY(!w.save());
        QVERIFY(w.close());
        QVERIFY(QFile::exists(nic + ".lock")); // Ana's lock is left alone
    }

    // D72: project settings are applied on open and saved with the .nic (layers, cut, scale, paper, units).
    void projectSettingsTravelWithTheNic()
    {
        QTemporaryDir tmp;
        const QString nic = tmp.filePath(QStringLiteral("ajustes.nic"));
        {
            kimbim::MainWindow w(nullptr, /*quiet=*/true);
            QVERIFY(w.newProject());
            QVERIFY(w.createLayer(QStringLiteral("A-WALL")));
            QVERIFY(w.setProjectSettings({{"plan_cut_height", 1.0}, {"sheet_paper", "A3"}, {"drawing_scale", 50},
                                          {"length_unit", "mm"}, {"length_decimals", 0}}));
            QVERIFY(w.isDirty());
            QCOMPARE(w.formatLength(3.5), QLocale().toString(3500.0, 'f', 0) + QStringLiteral(" mm"));
            QVERIFY(!w.setProjectSettings({{"drawing_scale", 0}})); // refused, nothing changes
            w.setLayerVisible(QStringLiteral("A-WALL"), false);
            QVERIFY(w.saveAs(nic));
            QVERIFY(w.close());
        }
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.openPath(nic));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(w.planCutHeight(), 1.0);
        QCOMPARE(w.projectSettings().value("hidden_layers").toArray(), QJsonArray({"A-WALL"}));
        QCOMPARE(w.projectSettings().value("sheet_paper").toString(), QString("A3"));
        QVERIFY(!w.isDirty());
        const QString number = w.addSheet(w.projectSettings().value("sheet_paper").toString(), QStringLiteral("S"));
        QVERIFY(!number.isEmpty());
        QVERIFY(w.close());
    }

    // D92: on a small screen the side panels shrink first, when asked.
    void panelsShrinkFirstWhenAsked()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        if (w.screen()->availableGeometry().width() < 1300)
            QSKIP("the offscreen screen is narrower than the window this test needs");
        QVERIFY(w.newProject());
        QSignalSpy widths(w.dockLayout(), &kimbim::DockLayout::sideWidthsChanged);
        w.show(); // resize events are delivered once the window is shown (offscreen here)
        QApplication::processEvents();
        w.preferences().setValue(QStringLiteral("panels_shrink_first"), true);
        w.resize(900, 700);
        QApplication::processEvents();
        QVERIFY(widths.count() >= 1);
        QCOMPARE(widths.last().at(1).toInt(), 220); // the panels shrink
        w.resize(1300, 800);
        QApplication::processEvents();
        QCOMPARE(widths.last().at(1).toInt(), 280); // back to their normal width
    }

    void projectSettingsDialogReportsOnlyChanges()
    {
        kimbim::ProjectSettingsDialog d({{"plan_cut_height", 1.2}, {"drawing_scale", 100}, {"sheet_paper", "A1"},
                                         {"length_unit", "m"}, {"length_decimals", 2},
                                         {"scales", QJsonArray{500, 100, 50, 20}},
                                         {"ifc_status_default", "existing"}}, /*kept=*/false, nullptr);
        QVERIFY(d.findChild<QLabel*>("notKeptNote")->isVisibleTo(&d));
        auto* settingsScroll = d.findChild<QScrollArea*>(QStringLiteral("projectSettingsScroll"));
        QVERIFY(settingsScroll && settingsScroll->widgetResizable());
        auto* reference = d.findChild<QComboBox*>("levelReference"); // D92
        auto* sea = d.findChild<QDoubleSpinBox*>("seaLevel");
        QVERIFY(reference && sea);
        QVERIFY(!sea->isEnabled()); // the datum only matters for the sea-level reference
        d.findChild<QComboBox*>("sheetPaper")->setCurrentText("A3");
        d.findChild<QComboBox*>("drawingScale")->setCurrentText("50"); // D93: a scale from the list
        d.findChild<QDoubleSpinBox*>("viewDepth")->setValue(0.8); // D91: Revit's view range
        auto* ifcStatus = d.findChild<QComboBox*>("ifcStatusDefault");
        QCOMPARE(ifcStatus->currentData().toString(), QStringLiteral("existing")); // D91 default
        ifcStatus->setCurrentIndex(1); // To be demolished
        reference->setCurrentIndex(reference->findData("sea"));
        QVERIFY(sea->isEnabled());
        sea->setValue(120.5);
        d.findChild<QComboBox*>("stairArrow")->setCurrentIndex(2); // D92: both ends
        d.findChild<QCheckBox*>("stairRiserNumbers")->setChecked(true);
        QCOMPARE(d.changes(), QJsonObject({{"sheet_paper", "A3"}, {"drawing_scale", 50},
            {"ifc_status_default", "demolish"}, {"view_depth", 0.8},
            {"level_reference", "sea"}, {"sea_level", 120.5},
            {"stair_arrow", "both"}, {"stair_riser_numbers", true}}));
    }

    // D72: an IFC edited directly keeps no settings, so showing or hiding a layer isn't unsaved work.
    void layerStatesOfAnIfcEditedDirectlyAreNotUnsavedWork()
    {
        QTemporaryDir tmp;
        const QString ifc = tmp.filePath(QStringLiteral("directo.ifc"));
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.preferences().setValue("open_ifc", "edit_ifc");
        QVERIFY(w.newProject());
        QVERIFY(w.createLayer(QStringLiteral("A-WALL")));
        QVERIFY(w.saveAs(ifc));
        QVERIFY(!w.isDirty());
        w.setLayerVisible(QStringLiteral("A-WALL"), false);
        QVERIFY(!w.isDirty());
        QVERIFY(w.close());
    }

    // D72: an automatic version every N saves.
    void automaticVersionsEveryNSaves()
    {
        QTemporaryDir tmp;
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        QVERIFY(w.saveAs(tmp.filePath(QStringLiteral("auto.nic"))));
        w.preferences().setValue("auto_version", "saves");
        w.preferences().setValue("auto_version_every", 2);
        w.setSelection(w.viewport()->guids());
        QVERIFY(w.applyName(QStringLiteral("uno")));
        QVERIFY(w.save());
        QCOMPARE(w.history().size(), 1);
        QVERIFY(w.applyName(QStringLiteral("dos")));
        QVERIFY(w.save());
        QCOMPARE(w.history().size(), 2);
        QCOMPARE(w.history().first().toObject().value("message").toString(), QString("Automatic version"));
        QVERIFY(w.close());
    }

    // D72: the recovery copy of unsaved work comes back after a "crash".
    void recoveryCopyComesBack()
    {
        QString wall;
        {
            kimbim::MainWindow w(nullptr, /*quiet=*/true);
            QVERIFY(w.newProject());
            w.setTool(kimbim::MainWindow::Tool::Wall);
            w.wallTool()->click({0, 0});
            w.wallTool()->click({5, 0});
            w.wallTool()->finish();
            w.setTool(kimbim::MainWindow::Tool::None);
            wall = w.viewport()->guids().first();
            QVERIFY(w.writeRecovery());
            // A crash: the model goes away without the window closing (no close_document).
            QString error;
            kimbim::PythonEngine::instance().callJson("new_project", {QStringLiteral("x")}, &error);
        } // destroyed without close()
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        const QJsonArray items = w.recoveries();
        QVERIFY(!items.isEmpty());
        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.recoverFrom(items.first().toObject().value("id").toString()));
        QVERIFY(loaded.wait(60000));
        QVERIFY(w.viewport()->guids().contains(wall));
        QVERIFY(w.isDirty());
        QVERIFY(w.close()); // quiet close discards: the copy is cleared
        QVERIFY(w.recoveries().isEmpty());
    }

    // D72: office templates: save one, start a project from it, first save makes its history.
    void projectsStartFromOfficeTemplates()
    {
        QTemporaryDir tmp;
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.preferences().setValue("templates_folder", tmp.filePath(QStringLiteral("Plantillas")));
        QVERIFY(w.newProject());
        w.setTool(kimbim::MainWindow::Tool::Wall);
        w.wallTool()->click({0, 0});
        w.wallTool()->click({5, 0});
        w.wallTool()->finish();
        w.setTool(kimbim::MainWindow::Tool::None);
        const QString original = w.viewport()->guids().first();
        QVERIFY(w.saveAsTemplate(QStringLiteral("Oficina")));
        QVERIFY(!w.saveAsTemplate(QStringLiteral("Oficina"))); // exists; quiet mode doesn't replace
        QVERIFY(w.saveAsTemplate(QStringLiteral("Oficina"), /*replace=*/true));
        const QString path = tmp.filePath(QStringLiteral("Plantillas/Oficina.nic"));
        QVERIFY(QFile::exists(path));

        QSignalSpy loaded(&w, &kimbim::MainWindow::loadFinished);
        QVERIFY(w.newFromTemplate(path));
        QVERIFY(loaded.wait(60000));
        QCOMPARE(w.viewport()->elementCount(), 1);
        QVERIFY(!w.viewport()->guids().contains(original)); // new ids
        QVERIFY(w.windowTitle().contains(QStringLiteral("Untitled")));
        QVERIFY(!w.save()); // untitled: quiet mode can't ask where
        QVERIFY(w.saveAs(tmp.filePath(QStringLiteral("nuevo.nic"))));
        QCOMPARE(w.history().first().toObject().value("message").toString(), QString("Created from Oficina"));
        QVERIFY(w.close());
    }

    // Final review: a file that fails to open leaves the open .nic as it was (lock held, still saves).
    void aFailedOpenLeavesTheOpenNicAttached()
    {
        QTemporaryDir tmp;
        const QString nic = tmp.filePath(QStringLiteral("a.nic"));
        const QString junk = tmp.filePath(QStringLiteral("junk.nic"));
        QFile bad(junk);
        QVERIFY(bad.open(QIODevice::WriteOnly));
        bad.write("not a zip");
        bad.close();
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        QVERIFY(w.newProject());
        QVERIFY(w.saveAs(nic));
        QVERIFY(!w.openPath(junk));
        QVERIFY(QFile::exists(nic + ".lock"));
        QCOMPARE(w.documentState().value("name").toString(), QString("a.nic"));
        QVERIFY(w.save());
        QVERIFY(w.close());
    }

    // The parity round: georeferencing, terrain, issues (BCF) and purging unused types are in the menus.
    void parityRoundActionsExist()
    {
        kimbim::MainWindow w(nullptr, true);
        for (const char* name : {"actionGeoreferencing", "actionTerrain", "actionIssues", "actionPurgeTypes",
                 "actionDetailTool", "actionExportIfc", "actionLinkModel", "actionLinks",
                 "actionCurtainWallSettings", "actionBuildingPad", "actionImportMesh",
                 "actionImportPointCloud", "actionCropRegion", "actionClearCropRegion",
                 "actionViewRange", "actionClearViewRange", "actionCreate3DDocument",
                 "actionDrawingScale", "actionCropDrawing", "actionClearDrawingCrop",
                 "actionExportImage", "actionWalkMode", "actionSplitView", "actionDependentView", "actionHideInView", "actionShowAllInView", "actionSymbolicLine",
                 "actionDetailCoarse", "actionDetailMedium", "actionDetailFine", "actionDetailAll",
                 "actionAlign", "actionMarqueeSelection", "actionCeiling",
                 "actionWallOpening", "actionOverallDimension", "actionElevate",
                 "actionLock", "actionUnlock", "actionGroup", "actionUngroup", "actionFillFromShape",
                 "actionGridDimension", "actionPublishSheetSet", "actionNewRevision", "actionAreaPlan",
                 "actionAttributeManager", "actionKeynotes", "actionMake2DBlock", "actionInsert2DBlock",
                 "actionSunAnimation", "actionConvertUnderlay", "actionMassingBox",
                 "actionAddGuideLine", "actionClearGuideLines", "actionSketchStyle", "actionXray",
                 "actionSkylight", "actionCornerWindow", "actionPlugins", "actionCostEstimate",
                 "actionConstructionSequence", "actionShareWebPage", "actionPushPull", "actionMeshLink",
                 "actionEnergyReport", "actionVisualScripts", "actionAnalyticalModel", "actionAIVisualiser",
                 "actionWalkthrough"})
            QVERIFY2(action(w, name), name);
    }

    // D131/D135: the customisation menus are in View and list what the window has.
    void customisationMenusExist()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.findChild<QMenu*>(QStringLiteral("menuWorkspaces")));
        QVERIFY(w.findChild<QMenu*>(QStringLiteral("menuToolbars")));
        QVERIFY(w.findChild<QFileSystemWatcher*>(QStringLiteral("linkWatcher"))); // D140
    }

    // D249: the Walkthrough dialog adds the 3D view's cameras, saves them with the project, previews
    // the path in the view and deletes it again.
    void walkthroughDialogSavesCameras()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        kimbim::Viewport* v = w.viewport();
        QAction* open = w.findChild<QAction*>(QStringLiteral("actionWalkthrough"));
        QVERIFY(open);
        open->trigger();
        auto* dialog = w.findChild<QDialog*>(QStringLiteral("walkthroughDialog"));
        QVERIFY(dialog && dialog->isVisible() && !dialog->isModal());
        open->trigger(); // a second trigger raises the same dialog
        QCOMPARE(w.findChildren<QDialog*>(QStringLiteral("walkthroughDialog")).size(), 1);
        auto* add = dialog->findChild<QPushButton*>(QStringLiteral("walkthroughAdd"));
        auto* table = dialog->findChild<QTableWidget*>(QStringLiteral("walkthroughCameras"));
        QVERIFY(add && table);
        v->setCamera(gp_Pnt(0, -10, 1.7), gp_Pnt(0, 0, 1.5), gp_Dir(0, 0, 1), true, 50.0, 1.0);
        add->click();
        v->setCamera(gp_Pnt(10, 0, 1.7), gp_Pnt(0, 0, 1.5), gp_Dir(0, 0, 1), true, 50.0, 1.0);
        add->click();
        QCOMPARE(table->rowCount(), 2);
        dialog->findChild<QDoubleSpinBox*>(QStringLiteral("walkthroughSeconds"))->setValue(2.0);
        dialog->findChild<QSpinBox*>(QStringLiteral("walkthroughFps"))->setValue(10);
        dialog->findChild<QComboBox*>(QStringLiteral("walkthroughName"))->setCurrentText(QStringLiteral("Approach"));
        dialog->findChild<QPushButton*>(QStringLiteral("walkthroughSave"))->click();
        const QJsonArray saved = kimbim::PythonEngine::instance().callJson("walkthroughs", {}).object()
                                     .value("walkthroughs").toArray();
        QCOMPARE(saved.size(), 1);
        const QJsonObject walk = saved[0].toObject();
        QCOMPARE(walk.value("name").toString(), QStringLiteral("Approach"));
        QCOMPARE(walk.value("frames").toInt(), 21);
        QCOMPARE(walk.value("cameras").toArray()[0].toObject().value("eye").toArray()[1].toDouble(), -10.0);
        auto* preview = dialog->findChild<QPushButton*>(QStringLiteral("walkthroughPreview"));
        preview->setChecked(true); // plays at 10 frames/s: two seconds to the last camera
        QTRY_VERIFY_WITH_TIMEOUT(!preview->isChecked(), 10000);
        QVERIFY(std::abs(v->view()->Camera()->Eye().X() - 10.0) < 1e-6);
        if (kimbim::PythonEngine::instance().callJson("ffmpeg_state", {}).object().value("found").toBool()) {
            QTemporaryDir out;
            dialog->findChild<QSpinBox*>(QStringLiteral("walkthroughWidth"))->setValue(160);
            dialog->findChild<QSpinBox*>(QStringLiteral("walkthroughHeight"))->setValue(120);
            dialog->findChild<QCheckBox*>(QStringLiteral("walkthroughKeepFrames"))->setChecked(true);
            const QString video = QDir(out.path()).filePath(QStringLiteral("walk.mp4"));
            dialog->findChild<QLineEdit*>(QStringLiteral("walkthroughOutput"))->setText(video);
            v->setCamera(gp_Pnt(5, 5, 5), gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), true, 45.0, 1.0);
            dialog->findChild<QPushButton*>(QStringLiteral("walkthroughRender"))->click();
            QVERIFY(std::abs(v->view()->Camera()->Eye().X() - 5.0) < 1e-6); // the camera is put back
            if (QGuiApplication::platformName() == QLatin1String("offscreen")) {
                // no OpenGL window headless (Viewport::ensureWindow): the render stops at the first frame
                QVERIFY(!QFileInfo::exists(video));
            } else { // a real platform (QT_QPA_PLATFORM=windows): 21 frames and the video
                QVERIFY2(QFileInfo(video).size() > 0, qPrintable(w.statusStrip()->message()));
                QCOMPARE(QDir(QDir(out.path()).filePath(QStringLiteral("walk-frames")))
                             .entryList({QStringLiteral("frame-*.png")}).size(), 21);
            }
        }
        kimbim::PythonEngine::instance().callJson("delete_walkthrough", {QStringLiteral("Approach")});
        QCOMPARE(kimbim::PythonEngine::instance().callJson("walkthroughs", {}).object()
                     .value("walkthroughs").toArray().size(), 0);
        dialog->close();
    }

    // BCF viewpoints restore the camera: eye, target, up and projection.
    void bcfViewpointRestoresTheCamera()
    {
        kimbim::MainWindow w(nullptr, true);
        QVERIFY(w.newProject());
        kimbim::Viewport* v = w.viewport();
        v->setCamera(gp_Pnt(10, -5, 2), gp_Pnt(0, 0, 1), gp_Dir(0, 0, 1), true, 55.0, 1.0);
        QVERIFY(v->isPerspective());
        QCOMPARE(v->view()->Camera()->Eye().X(), 10.0);
        QCOMPARE(v->view()->Camera()->Center().Z(), 1.0);
        v->setCamera(gp_Pnt(3, 4, 5), gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0), false, 60.0, 2.0);
        QVERIFY(!v->isPerspective());
        QCOMPARE(v->view()->Camera()->Eye().Y(), 4.0);
    }

    // View menu: the free work plane actions go through the bridge; "Use level" disables it.
    void workPlaneCommands()
    {
        kimbim::MainWindow w(nullptr, true);
        QAction* freePlane = w.findChild<QAction*>(QStringLiteral("actionFreeWorkPlane"));
        QAction* levelPlane = w.findChild<QAction*>(QStringLiteral("actionUseLevelWorkPlane"));
        QVERIFY(freePlane && levelPlane);
        QVERIFY(w.findChild<QAction*>(QStringLiteral("actionWorkPlaneRotation")));
        QAction* tiltPlane = w.findChild<QAction*>(QStringLiteral("actionWorkPlaneTilt")); // D219
        QVERIFY(tiltPlane);
        QVERIFY(w.newProject());
        w.viewport()->setPlanView(0);
        w.viewport()->setPlanRotation(M_PI / 2);
        QVERIFY(std::abs(w.viewport()->planRotation() - M_PI / 2) < 1e-9);
        const gp_Dir up = w.viewport()->view()->Camera()->Up();
        QVERIFY(std::abs(up.X() + 1.0) < 1e-6 && std::abs(up.Y()) < 1e-6);
        kimbim::PythonEngine::instance().callJson("set_work_plane",
            {QStringLiteral("2.5"), QStringLiteral("true"), QStringLiteral("0"),
                QStringLiteral("30"), QStringLiteral("45")});
        levelPlane->trigger();
        const QJsonObject state = kimbim::PythonEngine::instance().callJson("work_plane", {}).object();
        QVERIFY(!state.value("enabled").toBool());
        QCOMPARE(state.value("tilt").toDouble(), 0.0); // D219: "use level" is level again
        QCOMPARE(state.value("bearing").toDouble(), 0.0);
    }
    // Edit menu: the three solid operations are wired (the bridge operations are covered in Python).
    void solidCutAction()
    {
        kimbim::MainWindow w(nullptr, true);
        for (const char* name : {"actionSolidCut", "actionSolidIntersect", "actionSolidUnion", "actionSolidSets"})
            QVERIFY2(w.findChild<QAction*>(QLatin1String(name)), name);
        QVERIFY(w.findChild<QAction*>(QStringLiteral("actionSolidCut"))->toolTip().contains(
            QStringLiteral("two or more")));
    }
};

QTEST_MAIN(TestMainWindow)
#include "test_main_window.moc"
