// SPDX-License-Identifier: GPL-3.0-or-later
#define _USE_MATH_DEFINES
#include "MainWindow.h"
#include "QolTools.h"
#include "Tracker.h"
#include "Units.h"
#include "DockLayout.h"
#include "ShortcutsDialog.h"
#include <DockManager.h>
#include <DockWidget.h>
#include "Scene.h"
#include "Icons.h"
#include "StatusStrip.h"
#include "LibraryPanel.h"
#include "ToolOptionsBar.h"
#include "ToolPalette.h"
#include "ToolbarDialog.h"
#include "ProposalBar.h"
#include "ProposalDialog.h"
#include "AssistantPanel.h"
#include "ViewCube.h"
#include "TitleBar.h"
#include "ViewHost.h"

#include <Graphic3d_Camera.hxx>

#include <QApplication>
#include <QScreen>
#include <QCloseEvent>
#include <QShowEvent>
#include <QSettings>
#include <QStandardPaths>
#include <QFile>
#include <QDoubleSpinBox>
#include <QLabel>
#include <QGroupBox>
#include <QPainter>
#include <QPixmap>
#include <QToolBar>
#include <QFileDialog>
#include <QFileInfo>
#include <algorithm>
#include <array>

#include <QElapsedTimer>
#include <QInputDialog>
#include <QColorDialog>
#include <QToolTip>
#include <QHBoxLayout>
#include <QSlider>
#include <QSpinBox>
#include <QTimeEdit>
#include <QVBoxLayout>
#include <QListWidget>
#include <QDir>
#include <QFormLayout>
#include <QDateTimeEdit>
#include <QDialogButtonBox>
#include <QDesktopServices>
#include <QDateEdit>
#include <QUrl>
#include <QDialog>
#include <QMenu>
#include <QActionGroup>
#include <QPainter>
#include <QPainterPath>
#include <QToolButton>
#include <QSignalBlocker>
#include <cmath>
#include <optional>
#include <gp_Ax2.hxx>
#include <gp_Dir.hxx>
#include <gp_Pln.hxx>
#include <gp_Pnt.hxx>
#include <memory>
#include <QLocale>
#include <QComboBox>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLineEdit>
#include <QPlainTextEdit>
#include <QClipboard>
#include <QRegularExpression>
#include <QLineF>
#include <QTreeWidgetItem>
#include <QJsonObject>
#include <QMenuBar>
#include <QMessageBox>
#include <QStatusBar>
#include <QPointer>
#include <QProgressDialog>
#include <QPushButton>
#include <QEventLoop>
#include <QTabBar>
#include <QTabWidget>
#include <QProgressDialog>
#include <QPushButton>
#include <QFileSystemWatcher>
#include <QProcess>
#include <QTimer>
#include <QHeaderView>
#include <QTableWidget>
#include <QCheckBox>
#include <QDateTime>
#include <QPushButton>

#include <limits>

#include "CombineDialog.h"
#include "Graphics.h"
#include "GraphicsDialogs.h"
#include "PenGrid.h"
#include "CutPlaneOverlay.h"
#include "CutPlanes.h"
#include "CutPlanesPanel.h"
#include "Cuts.h"
#include "DrawingView.h"
#include "DrawingsPanel.h"
#include "SectionPath.h"
#include "SheetExport.h"
#include "SheetDialog.h"
#include "SheetsPanel.h"
#include "SchedulesDialog.h"
#include "ElementBatch.h"
#include "HistoryPanel.h"
#include "LayersPanel.h"
#include "LevelsBar.h"
#include "LevelsDialog.h"
#include "MaterialsDialog.h"
#include "InputAidsController.h"
#include "MeasureController.h"
#include "HostTool.h"
#include "PolygonTool.h"
#include "GripTool.h"
#include "ModifyTool.h"
#include "RotateTool.h"
#include "TwoPointTool.h"
#include "WallTool.h"
#include "MeshChunk.h"
#include "ModelLoader.h"
#include "ModelTreePanel.h"
#include "PreferencesDialog.h"
#include "GitDialog.h"
#include "Theme.h"
#include "ProjectSettingsDialog.h"
#include "PropertiesPanel.h"
#include "PythonEngine.h"
#include "Viewport.h"
#include "DraftTool.h"

namespace kimbim {

namespace {

// D217: the section box is six named cut planes, so each face gets the standard drag handle.
bool isSectionBoxPlane(const CutPlane& plane)
{
    return QString::fromStdString(plane.name).startsWith(QLatin1String("Section box: "));
}

// Imperial and metric project units: the model is in metres; these convert for display and input.
double unitFactor(const QString& unit){
    if (unit == QLatin1String("mm")) return 1000.0;
    if (unit == QLatin1String("cm")) return 100.0;
    if (unit == QLatin1String("ft")) return 1.0 / 0.3048;
    if (unit == QLatin1String("in")) return 1.0 / 0.0254;
    return 1.0;
}

double unitToMetres(const QString& unit)
{
    return 1.0 / unitFactor(unit);
}

double areaFactor(const QString& unit)
{
    if (unit == QLatin1String("mm²")) return 1000000.0;
    if (unit == QLatin1String("cm²")) return 10000.0;
    if (unit == QLatin1String("ft²")) return 1.0 / (0.3048 * 0.3048);
    if (unit == QLatin1String("in²")) return 1.0 / (0.0254 * 0.0254);
    return 1.0;
}

// D97: the tools whose settings can be favourites, by a name kept in the project.
QString favouriteTool(MainWindow::Tool tool)
{
    using T = MainWindow::Tool;
    switch (tool) {
    case T::Wall: return QStringLiteral("wall");
    case T::Slab: return QStringLiteral("slab");
    case T::Door: return QStringLiteral("door");
    case T::Window: return QStringLiteral("window");
    case T::Column: return QStringLiteral("column");
    case T::Beam: return QStringLiteral("beam");
    case T::Roof: return QStringLiteral("roof");
    case T::Stair: return QStringLiteral("stair");
    case T::Railing: return QStringLiteral("railing");
    case T::Object: return QStringLiteral("object");
    default: return QString();
    }
}

} // namespace

void readDrafting(const QJsonObject& o, Viewport::Annotation* a); // D84, DraftTools.cpp
void readStairSymbols(const QJsonObject& data, QVector<Viewport::Annotation>* list); // D88, StairTools.cpp

namespace {
// Adds the time spent in a scope to a named counter.
struct StepTimer {
    QHash<QString, double>& into;
    const char* name;
    QElapsedTimer t;
    StepTimer(QHash<QString, double>& h, const char* n) : into(h), name(n) { t.start(); }
    ~StepTimer() { into[QLatin1String(name)] += double(t.nsecsElapsed()) / 1e6; }
};
} // namespace

MainWindow::MainWindow(QWidget* parent, bool quiet, int chunkSize)
    : QMainWindow(parent)
    , m_quiet(quiet)
    , m_prefs(quiet ? QString() : Preferences::defaultPath())
    , m_scene(new Scene(this))
    , m_viewport(new Viewport(m_scene))
    , m_tree(new ModelTreePanel(this))
    , m_properties(new PropertiesPanel(this))
    , m_loader(new ModelLoader(chunkSize))
{
    m_prefs.load();
    applyTheme(m_prefs.theme()); // Appearance, before the window is built
    applyNetworkPreferences();
    applyViewPreferences(); // D92: the field of view and the home view, before any view is used
    qRegisterMetaType<kimbim::MeshChunk>();
    // D71: the bottom bar (pen, layers, zoom, selection, messages) replaces the status bar.
    m_status = new StatusStrip(this);
    auto* bottom = new QToolBar(tr("Status"), this);
    bottom->setObjectName(QStringLiteral("statusToolbar"));
    bottom->setMovable(false);
    bottom->setFloatable(false);
    bottom->addWidget(m_status);
    addToolBar(Qt::BottomToolBarArea, bottom);
    statusBar()->hide();
    connect(m_status, &StatusStrip::activeLayerRequested, this, &MainWindow::setActiveLayer);
    connect(m_status, &StatusStrip::purposeRequested, this, [this](const QString& name) {
        if (name != m_viewport->graphics().purpose())
            setPurpose(name);
    });
    connect(m_status, &StatusStrip::graphicsPopupRequested, this, &MainWindow::editPurposePieces);
    connect(m_status, &StatusStrip::statusForNewRequested, this, &MainWindow::setStatusForNew);
    connect(m_status, &StatusStrip::penRequested, this, [this] {
        const Graphics& g = m_viewport->graphics();
        const int pen = PenGrid::pick(m_status->findChild<QWidget*>(QStringLiteral("penButton")), g.pens(),
            g.penNames(), g.currentPen());
        if (pen > 0)
            setCurrentPen(pen);
    });
    connect(m_status, &StatusStrip::layerVisibilityToggled, this, &MainWindow::setLayerVisible);
    if (m_gridSnap) { // D98: grid snap in reach, as in Archicad's status bar
        m_gridSnap->setIconText(tr("Grid snap"));
        m_status->addToggle(m_gridSnap);
    }
    // D102 phase 2: the agent's proposal bar and the live session's queue. It lives in its own toolbar
    // under the title bar: a plain overlay on the 3D view can be hidden by the OpenGL surface (owner
    // feedback), and the top is always in sight.
    m_proposalBar = new ProposalBar(this);
    m_proposalToolbar = new QToolBar(tr("Agent proposals"), this);
    m_proposalToolbar->setObjectName(QStringLiteral("proposalToolbar"));
    m_proposalToolbar->setMovable(false);
    m_proposalToolbar->setFloatable(false);
    m_proposalBar->setMinimumWidth(640);
    m_proposalBar->setMinimumHeight(30);
    m_proposalToolbar->addWidget(m_proposalBar);
    m_proposalToolbar->setMinimumHeight(36);
    // Top, under the menu: the bottom area is where the 3D surface has been seen to overdraw on a
    // scaled Windows display. A waiting proposal must be impossible to miss.
    addToolBar(Qt::TopToolBarArea, m_proposalToolbar);
    m_proposalToolbar->hide();
    connect(m_proposalBar, &ProposalBar::reviewRequested, this, &MainWindow::reviewProposal);
    connect(m_proposalBar, &ProposalBar::acceptRequested, this,
        [this](const QString& task) { acceptProposal(task); });
    connect(m_proposalBar, &ProposalBar::rejectRequested, this, &MainWindow::rejectProposal);
    connect(m_proposalBar, &ProposalBar::proposalsChanged, this, [this](bool any) {
        // A QWidgetAction inside a hidden toolbar keeps its widget hidden; show the toolbar first and
        // then the bar itself, and hide the bar before the toolbar.
        if (any) {
            m_proposalToolbar->setVisible(true);
            m_proposalBar->setVisible(true);
        } else {
            m_proposalBar->setVisible(false);
            m_proposalToolbar->setVisible(false);
        }
    });
    connect(m_status, &StatusStrip::agentDisconnectRequested, this, &MainWindow::stopAgentLive);
    m_agentPoll = new QTimer(this);
    m_agentPoll->setInterval(150);
    connect(m_agentPoll, &QTimer::timeout, this, &MainWindow::pollAgentLive);
    m_agentPoll->start();

    m_livePoll = new QTimer(this);
    m_livePoll->setInterval(150);
    connect(m_livePoll, &QTimer::timeout, this, &MainWindow::pollLiveCollab);
    m_livePoll->start();
    setWindowTitle(QStringLiteral("NicBim"));
    resize(1280, 800);
    // The plan-cut height slider at the right edge of the active model view (owner feedback).
    m_cutColumn = new QWidget(this);
    auto* cutColumn = new QVBoxLayout(m_cutColumn);
    cutColumn->setContentsMargins(4, 6, 4, 6);
    m_cutLabel = new QLabel(m_cutColumn);
    m_cutLabel->setAlignment(Qt::AlignHCenter);
    m_cutSlider = new QSlider(Qt::Vertical, m_cutColumn);
    m_cutSlider->setObjectName(QStringLiteral("planCutSlider"));
    m_cutSlider->setToolTip(tr("Plan cut height above the active level (drag to cut the model)"));
    m_cutSlider->setRange(0, 300);
    m_cutSlider->setValue(120);
    m_cutSlider->setTickPosition(QSlider::TicksLeft);
    m_cutSlider->setTickInterval(50);
    cutColumn->addWidget(m_cutLabel);
    cutColumn->addWidget(m_cutSlider, 1, Qt::AlignHCenter);
    // D71: the 3D view is the first center tab; plans, drawings and sheets open next to it, and any
    // tab can be dragged out to its own window.
    m_dock = new DockLayout(this);
    auto* host = new ViewHost(m_viewport);
    m_hosts.insert(QStringLiteral("3d"), host);
    host->adoptChrome(nullptr, m_cutColumn);
    m_dock->addView(QStringLiteral("3d"), tr("3D"), host, false);
    connect(m_dock, &DockLayout::currentChanged, this, &MainWindow::activateView);
    connect(m_dock, &DockLayout::closeRequested, this, &MainWindow::closeView);
    // D75: one row of chrome instead of the native title bar, a menu row and a top toolbar.
    TitleBar::install(this);
    m_titleBar = new TitleBar(this);
    setMenuWidget(m_titleBar);
    m_menuBar = m_titleBar->menuBar();
    buildMenus();
    buildDocks();
    buildCutsToolbar();    // the level and the cuts, after the menus
    buildModelingToolbar();
    applyToolbarPreferences(); // D135: the toolbars the user chose to hide
    // D140: a linked IFC edited in another window reloads itself here.
    m_linkWatcher = new QFileSystemWatcher(this);
    m_linkWatcher->setObjectName(QStringLiteral("linkWatcher"));
    m_linkRefreshTimer = new QTimer(this);
    m_linkRefreshTimer->setSingleShot(true);
    m_linkRefreshTimer->setInterval(700); // editors often write in several bursts
    connect(m_linkRefreshTimer, &QTimer::timeout, this, &MainWindow::refreshLinksIfStale);
    connect(m_linkWatcher, &QFileSystemWatcher::fileChanged, this, [this] { m_linkRefreshTimer->start(); });
    connect(m_linkWatcher, &QFileSystemWatcher::directoryChanged, this, [this] { m_linkRefreshTimer->start(); });
    buildVersions();       // the Versions menu and the title bar's Versions button
    buildPalette();
    buildQolTools();       // context menu, command search, repeat, undo history, toggles, drops
    applyShortcutOverrides(this); // saved user rebindings, after every menu/tool action exists
    applyTitleBarPreferences(); // D92: which title bar controls the preferences keep
    m_status->showMessage(tr("Ready"));

    m_loader->moveToThread(&m_thread);
    connect(&m_thread, &QThread::finished, m_loader, &QObject::deleteLater);
    connect(m_loader, &ModelLoader::opened, this, &MainWindow::onOpened);
    connect(m_loader, &ModelLoader::chunkReady, this, &MainWindow::onChunk);
    connect(m_loader, &ModelLoader::finished, this, &MainWindow::onFinished);
    connect(m_loader, &ModelLoader::failed, this, &MainWindow::onFailed);
    m_thread.start();

    // Selection sync: viewport -> tree + properties, tree -> viewport + properties.
    onEachView([this](Viewport* v) { connect(v, &Viewport::selectionChanged, this, [this](const QStringList& guids) {
        m_tree->selectGuids(guids);
        setSelection(guids);
    }); });
    connect(m_tree, &ModelTreePanel::guidsSelected, this, [this](const QStringList& guids) {
        m_viewport->selectGuids(guids);
        setSelection(guids);
    });
    connect(m_properties, &PropertiesPanel::propertyEdited, this, &MainWindow::applyPropertyEdit);
    connect(m_properties, &PropertiesPanel::statusEdited, this, [this](const QString& s) {
        // after the drop-down's own signal: setRenovationStatus rebuilds the panel
        QMetaObject::invokeMethod(this, [this, s] { setRenovationStatus(s); }, Qt::QueuedConnection);
    });
    connect(m_properties, &PropertiesPanel::materialEdited, this, [this](const QString& kind, const QString& name) {
        QMetaObject::invokeMethod(this, [this, kind, name] { setElementMaterial(kind, name); }, Qt::QueuedConnection);
    });
    connect(m_properties, &PropertiesPanel::nameEdited, this, &MainWindow::applyName);
    connect(m_properties, &PropertiesPanel::propertyRemoved, this, &MainWindow::removeProperty);
    connect(m_properties, &PropertiesPanel::addPropertyRequested, this, &MainWindow::addPropertyDialog);
    connect(m_properties, &PropertiesPanel::addPropertySetRequested, this, &MainWindow::addPropertySetDialog);
    connect(m_properties, &PropertiesPanel::typeEditRequested, this, &MainWindow::typeEditDialog);
    connect(m_properties, &PropertiesPanel::updateFromLibraryRequested, this, [this] { updateFromLibrary(); });
    connect(m_properties, &PropertiesPanel::objectSettingsRequested, this, [this] { editObjectSettings(); });
    connect(m_properties, &PropertiesPanel::customiseCopyRequested, this, [this] { customiseObjectCopy(); });
    connect(m_properties, &PropertiesPanel::resetToTypeRequested, this, &MainWindow::resetToType);
    connect(m_tree, &ModelTreePanel::isolateRequested, m_viewport, &Viewport::isolate);
    onEachView([this](Viewport* v) { connect(v, &Viewport::dragMoved, this, &MainWindow::dragMoveTo); });
    onEachView([this](Viewport* v) { connect(v, &Viewport::elementDoubleClicked, this, &MainWindow::activateElement); });
    connect(m_tree, &ModelTreePanel::guidActivated, this, &MainWindow::activateElement);
    onEachView([this](Viewport* v) { connect(v, &Viewport::zoomChanged, this, [this, v](double z) {
        if (v == m_viewport)
            m_status->setZoom(z);
    }); });
    onEachView([this](Viewport* v) { connect(v, &Viewport::dragReleased, this, &MainWindow::dragFinished); });
    onEachView([this](Viewport* v) {
        connect(v, &Viewport::cutPlaneDragStarted, this, [this] {
            const CutSettings& s = m_cuts[modelView()];
            m_cutDragBase = s.selectedPlane >= 0 && s.selectedPlane < s.planes.size()
                ? QVector<CutPlane>{s.planes[s.selectedPlane]}
                : QVector<CutPlane>{};
        });
        connect(v, &Viewport::cutPlaneDragged, this, [this](double metres) {
            CutSettings& s = m_cuts[modelView()];
            if (m_cutDragBase.isEmpty() || s.selectedPlane < 0 || s.selectedPlane >= s.planes.size())
                return;
            CutPlane p = m_cutDragBase.first();
            p.translate(metres);
            s.planes[s.selectedPlane] = p;
            applyCutsTo(modelView(), s);
            pushCutPlanesToPanel();
        });
        connect(v, &Viewport::cutPlaneDragFinished, this, [this] {
            m_cutDragBase.clear();
            pushCutPlanesToPanel();
        });
    });
    onEachView([this](Viewport* v) { connect(v, &Viewport::facePicked, this,
        [this](double x, double y, double z, double nx, double ny, double nz) {
            if (m_cutTool != CutTool::Face)
                return;
            if (addFaceCut(gp_Pnt(x, y, z), gp_Dir(nx, ny, nz))) {
                setTool(Tool::None); // one cut, then back to selection (owner feedback)
                m_status->showMessage(tr("Cut added. Select it in the Cut planes panel to move, hide or delete it."));
            }
        }); });
    onEachView([this](Viewport* v) { connect(v, &Viewport::facePickedOn, this,
        [this](const QString& guid, double x, double y, double z, double nx, double ny, double nz) {
            if (m_faceBuildPick) { // W16.4: a wall, slab or roof from the picked face
                m_faceBuildPick = false;
                if (m_viewport)
                    m_viewport->setFacePickMode(false);
                const QString kind = m_pendingFaceBuildKind;
                m_pendingFaceBuildKind.clear();
                const char* command = kind == QLatin1String("wall") ? "wall_from_face"
                    : (kind == QLatin1String("curtain") ? "curtain_from_face" : "slab_from_face");
                QStringList args{guid, QString::number(x, 'g', 17), QString::number(y, 'g', 17),
                                 QString::number(z, 'g', 17), QString::number(nx, 'g', 17),
                                 QString::number(ny, 'g', 17), QString::number(nz, 'g', 17)};
                if (kind != QLatin1String("wall") && kind != QLatin1String("curtain"))
                    args << kind;
                const QJsonObject r = bridge(command, args);
                if (!r.value("ok").toBool())
                    showError(tr("Element from face"), r.value("error").toString());
                else {
                    afterEdit(r);
                    m_status->showMessage(tr("Element created from the face"));
                }
                return;
            }
            if (m_splitFacePick) { // W12.5: split the picked face into two regions
                m_splitFacePick = false;
                if (m_viewport)
                    m_viewport->setFacePickMode(false);
                const QString materialA = m_pendingSplitMaterialA;
                const QString materialB = m_pendingSplitMaterialB;
                const QString axis = m_splitAxis;
                m_pendingSplitMaterialA.clear();
                m_pendingSplitMaterialB.clear();
                m_splitAxis.clear();
                const double reach = 1000.0;
                const double ux = axis == QLatin1String("X") ? 1.0 : 0.0;
                const double uy = axis == QLatin1String("Y") ? 1.0 : 0.0;
                const double uz = axis == QLatin1String("Z") ? 1.0 : 0.0;
                const QJsonObject r = bridge("split_face",
                    {guid, QString::number(x, 'g', 17), QString::number(y, 'g', 17),
                     QString::number(z, 'g', 17), QString::number(nx, 'g', 17),
                     QString::number(ny, 'g', 17), QString::number(nz, 'g', 17),
                     QString::number(x - ux * reach, 'g', 17), QString::number(y - uy * reach, 'g', 17),
                     QString::number(z - uz * reach, 'g', 17),
                     QString::number(x + ux * reach, 'g', 17), QString::number(y + uy * reach, 'g', 17),
                     QString::number(z + uz * reach, 'g', 17), materialA, materialB});
                if (!r.value("ok").toBool())
                    showError(tr("Split face"), r.value("error").toString());
                else {
                    afterEdit(r);
                    m_status->showMessage(tr("Face split into two regions"));
                }
                return;
            }
            if (m_paintFacePick) { // W12.5: paint the picked face
                m_paintFacePick = false;
                if (m_viewport)
                    m_viewport->setFacePickMode(false);
                const QString material = m_pendingPaintMaterial;
                m_pendingPaintMaterial.clear();
                const QJsonObject r = bridge("paint_face",
                    {guid, QString::number(x, 'g', 17), QString::number(y, 'g', 17),
                     QString::number(z, 'g', 17), QString::number(nx, 'g', 17),
                     QString::number(ny, 'g', 17), QString::number(nz, 'g', 17), material});
                if (!r.value("ok").toBool())
                    showError(tr("Paint face"), r.value("error").toString());
                else {
                    afterEdit(r);
                    m_status->showMessage(tr("Face painted with %1").arg(material));
                }
                return;
            }
            if (m_workPlaneFacePick) { // W16: a saved named work plane from the picked face
                m_workPlaneFacePick = false;
                if (m_viewport)
                    m_viewport->setFacePickMode(false);
                const QString name = m_pendingWorkPlaneName;
                m_pendingWorkPlaneName.clear();
                const QJsonObject r = bridge("save_work_plane",
                    {name,
                     QString::fromUtf8(QJsonDocument(QJsonArray{x, y, z}).toJson(QJsonDocument::Compact)),
                     QString::fromUtf8(QJsonDocument(QJsonArray{nx, ny, nz}).toJson(QJsonDocument::Compact)),
                     QString(), QString(), QString()});
                if (!r.value("ok").toBool())
                    showError(tr("Work plane"), r.value("error").toString());
                else
                    m_status->showMessage(tr("Work plane \"%1\" saved").arg(name));
                return;
            }
            if (!m_sketchFacePick)
                return;
            m_sketchFacePick = false;
            if (m_viewport)
                m_viewport->setFacePickMode(false);
            createSketchAt(z, m_pendingSketchName, QStringLiteral("face"),
                           QJsonArray{nx, ny, nz}, QJsonArray{x, y, z}, guid);
            m_pendingSketchName.clear();
        }); });
    onEachView([this](Viewport* v) { connect(v, &Viewport::hovered, this, [this](const QString& guid, const QPoint& at) {
        const QString hint = guid.isEmpty() ? QString() : m_tree->hintFor(guid);
        if (hint.isEmpty())
            QToolTip::hideText();
        else
            QToolTip::showText(at, hint, m_viewport);
    }); });
    connect(m_tree, &ModelTreePanel::hideRequested, this, [this](const QStringList& g) { m_viewport->setHidden(g, true); });
    connect(m_tree, &ModelTreePanel::showAllRequested, m_viewport, &Viewport::showAll);

    QString error;
    if (!PythonEngine::instance().start(&error))
        showError(tr("NicBim cannot start"), error);
    bridge("set_app_paths", {QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation)});
    applyFolderPreferences();
    bridge("set_author", {m_prefs.authorName(), m_prefs.authorEmail()});
    applyDrawingPrefs();
    m_sinceVersion.start();
    connect(&m_recoveryTimer, &QTimer::timeout, this, [this] {
        if (!PythonEngine::instance().busy() && isDirty())
            writeRecovery();
    });
    m_gitFetchTimer = new QTimer(this);
    connect(m_gitFetchTimer, &QTimer::timeout, this, &MainWindow::gitAutoFetch);
    restartRecoveryTimer();
    // The window layout of the last session (D71); tests and the self-test start from the default,
    // where the model view gets most of the width.
    m_dock->setSideWidths(40, 280); // D407: one column of tools on the left; D90: icon tabs need less on the right
    m_dock->captureDefault();
    if (!m_quiet) {
        QByteArray state = m_prefs.layout();
        if (state.isEmpty()) // once: the layout saved by the first D71 build
            state = QSettings().value(QStringLiteral("layout/state")).toByteArray();
        m_dock->restoreLayout(state);
        m_dock->dropStaleViews(); // plans, drawings and sheets have no viewport to restore
        restoreGeometry(m_prefs.windowGeometry()); // D75: size, position and maximized
    }
    // A corrupt layout or saved geometry (tens of thousands of pixels wide) would make Qt allocate a
    // ~4 GB backing store and die; catch it once the window is shown and fall back to a sane size.
    clampWindowSize();
    QTimer::singleShot(0, this, &MainWindow::clampWindowSize);
    if (!m_quiet && m_prefs.consoleOnStartup())
        QTimer::singleShot(0, this, [this] {
            if (QAction* console = findChild<QAction*>(QStringLiteral("actionConsole")))
                console->trigger();
        });
    if (!m_quiet && m_prefs.updateChannel() != QLatin1String("off"))
        QTimer::singleShot(5000, this, [this] {
            if (!PythonEngine::instance().isRunning())
                return;
            const QJsonObject r = bridge("check_for_updates",
                {QStringLiteral(KIMBIM_VERSION), m_prefs.updateChannel()});
            if (r.value("ok").toBool() && r.value("update").toBool())
                m_status->showMessage(tr("NicBim %1 is available: %2")
                    .arg(r.value("latest").toString(), r.value("url").toString()));
        });
}

void MainWindow::clampWindowSize()
{
    QScreen* s = screen();
    const QRect avail = s ? s->availableGeometry() : QRect(0, 0, 1920, 1080);
    const int capW = avail.width() * 4, capH = avail.height() * 4;
    const bool huge = width() > capW || height() > capH || minimumWidth() > capW || minimumHeight() > capH;
    if (m_clamping)
        return;
    if (isMaximized() && !huge) {
        const QRect frame = frameGeometry();
        if (frame.left() >= avail.left() && frame.top() >= avail.top()
            && frame.right() <= avail.right() && frame.bottom() <= avail.bottom())
            return; // the window manager fits it and the taskbar is respected
        // A frameless maximized window can cover the taskbar, hiding the status and proposal bars.
        // Fill the available work area explicitly instead.
        m_clamping = true;
        setWindowState(windowState() & ~Qt::WindowMaximized);
        setGeometry(avail);
        m_clamping = false;
        return;
    }
    // A geometry saved on a larger monitor can put the bottom toolbar (status strip, proposal bar)
    // below the screen. Fit the whole window, not only the absurd sizes that used to crash Qt.
    const bool tooWide = width() > avail.width();
    const bool tooTall = height() > avail.height();
    const bool offScreen = x() + width() > avail.right() + 1 || y() + height() > avail.bottom() + 1
        || x() < avail.left() || y() < avail.top();
    if (!huge && !tooWide && !tooTall && !offScreen)
        return;
    if (huge)
        qWarning("NicBim: the window asked for %dx%d (minimum %dx%d); clamping it to the screen", width(),
            height(), minimumWidth(), minimumHeight());
    m_clamping = true;
    if (huge) {
        m_dock->restoreLayout(QByteArray()); // the default layout: resets the splitter sizes
        setContentsMargins(0, 0, 0, 0); // a maximized window's frame margins (TitleBar) count in its minimum
        setMinimumSize(0, 0);
    }
    const int w = std::min(width(), avail.width());
    const int h = std::min(height(), avail.height());
    resize(w, h);
    // A window whose layout minimum is wider/taller than the screen cannot fit: put it at the top-left
    // instead of an undefined std::clamp(low > high).
    const int maxX = std::max(avail.left(), avail.right() - w + 1);
    const int maxY = std::max(avail.top(), avail.bottom() - h + 1);
    move(std::clamp(x(), avail.left(), maxX), std::clamp(y(), avail.top(), maxY));
    m_clamping = false;
}

void MainWindow::applyDrawingPrefs()
{
    bridge("set_drawing_timeout", {QString::number(m_prefs.drawingTimeout())});
    bridge("set_drawing_hlr", {m_prefs.drawingHlr()});
}

void MainWindow::resizeEvent(QResizeEvent* event)
{
    // A corrupt layout asks for a window of tens of thousands of pixels during layout, before the first
    // paint; catch it here (the ~4 GB backing store would otherwise fail in createDIB and crash).
    QMainWindow::resizeEvent(event);
    QScreen* s = screen();
    const QRect avail = s ? s->availableGeometry() : QRect(0, 0, 1920, 1080);
    // Too large for the screen (a geometry restored from a larger monitor, or a corrupt layout): the
    // bottom toolbar would be out of reach. Keep the whole window, status strip included, on screen.
    if (event->size().width() > avail.width() || event->size().height() > avail.height()
        || event->size().width() > avail.width() * 4 || event->size().height() > avail.height() * 4)
        clampWindowSize();
    // D92: on a small screen the side panels shrink first (off by default: the views take it).
    if (m_dock && m_prefs.panelsShrinkFirst()) {
        const bool small = width() < 1100;
        if (small != m_panelsShrunk) {
            m_panelsShrunk = small;
            m_dock->setSideWidths(40, small ? 220 : 280);
        }
    }
}

MainWindow::~MainWindow()
{
    stopAgentLive(); // the live discovery entry must go with the window
    bridge("discard_journal"); // D235: an orderly end is no crash: the operation log goes (a timed copy stays)
    for (QThread* t : std::as_const(m_drawingThreads))
        t->wait(); // a drawing being generated: its result is dropped
    stopLoading();
    m_thread.quit();
    m_thread.wait();
    // The 3D views go while the window still has its native handles: destroying the window destroys
    // its child windows, and a view torn down after that can't release its OpenGL context (D71).
    for (ViewHost* host : std::as_const(m_hosts))
        delete host->viewport();
    m_hosts.clear();
    m_viewport = nullptr;
}

void MainWindow::buildMenus()
{
    QMenu* file = m_menuBar->addMenu(tr("&File"));
    file->setObjectName(QStringLiteral("fileMenu"));
    m_fileMenu = file;
    QAction* newProjectAction = file->addAction(tr("&New project..."));
    newProjectAction->setObjectName(QStringLiteral("actionNewProject"));
    newProjectAction->setShortcut(QKeySequence::New);
    connect(newProjectAction, &QAction::triggered, this, &MainWindow::newProjectDialog);
    QAction* open = file->addAction(tr("&Open..."));
    open->setObjectName(QStringLiteral("actionOpen"));
    open->setShortcut(QKeySequence::Open);
    connect(open, &QAction::triggered, this, &MainWindow::openDialog);
    QAction* openProjectAction = file->addAction(tr("Open project &folder..."));
    openProjectAction->setObjectName(QStringLiteral("actionOpenProject"));
    connect(openProjectAction, &QAction::triggered, this, &MainWindow::openProjectDialog);
    QAction* cloneRemote = file->addAction(tr("Clone project from &remote..."));
    cloneRemote->setObjectName(QStringLiteral("actionCloneRemote"));
    cloneRemote->setToolTip(tr("Clone a NicGit project into a new folder"));
    connect(cloneRemote, &QAction::triggered, this, &MainWindow::cloneProjectDialog);
    m_recentMenu = file->addMenu(tr("&Recent files"));
    m_recentMenu->setObjectName(QStringLiteral("recentMenu"));
    connect(m_recentMenu, &QMenu::aboutToShow, this, &MainWindow::fillRecentMenu);
    file->addSeparator();
    QAction* saveAction = file->addAction(tr("&Save"));
    saveAction->setObjectName(QStringLiteral("actionSave"));
    saveAction->setShortcut(QKeySequence::Save);
    connect(saveAction, &QAction::triggered, this, [this] { save(); });
    QAction* saveAs = file->addAction(tr("Save &As..."));
    saveAs->setObjectName(QStringLiteral("actionSaveAs"));
    saveAs->setShortcut(QKeySequence(Qt::CTRL | Qt::SHIFT | Qt::Key_S));
    connect(saveAs, &QAction::triggered, this, &MainWindow::saveAsDialog);
    QAction* saveFolder = file->addAction(tr("Save as project f&older..."));
    saveFolder->setObjectName(QStringLiteral("actionSaveAsFolder"));
    connect(saveFolder, &QAction::triggered, this, &MainWindow::saveAsFolderDialog);
    QAction* exportIfc = file->addAction(tr("&Export IFC...")); // D117: what to export
    exportIfc->setObjectName(QStringLiteral("actionExportIfc"));
    exportIfc->setToolTip(tr("Export the model, a selection, a level or some classes to an IFC file"));
    connect(exportIfc, &QAction::triggered, this, &MainWindow::exportIfcDialog);
    QAction* changeSchema = file->addAction(tr("Change IFC &schema...")); // D241: IFC2X3 / IFC4 / IFC4X3
    changeSchema->setObjectName(QStringLiteral("actionChangeSchema"));
    changeSchema->setToolTip(tr("Convert the model to IFC4 or IFC4X3 (in a project, as a version of its own)"));
    connect(changeSchema, &QAction::triggered, this, [this] { changeSchemaDialog(); });
    QAction* exportGbxml = file->addAction(tr("Export &gbXML...")); // W9.1
    exportGbxml->setObjectName(QStringLiteral("actionExportGbxml"));
    exportGbxml->setToolTip(tr("Export the rooms as gbXML for energy analysis"));
    connect(exportGbxml, &QAction::triggered, this, [this] {
        const QString path = QFileDialog::getSaveFileName(this, tr("Export gbXML"),
            QDir::homePath() + QStringLiteral("/model.xml"), tr("gbXML file (*.xml)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("export_gbxml", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Export gbXML"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("gbXML written to %1").arg(QDir::toNativeSeparators(path)));
    });
    QAction* exportCobie = file->addAction(tr("Export &COBie...")); // W9.2
    exportCobie->setObjectName(QStringLiteral("actionExportCobie"));
    exportCobie->setToolTip(tr("Export a COBie workbook from the rooms, types and components"));
    connect(exportCobie, &QAction::triggered, this, [this] {
        const QString path = QFileDialog::getSaveFileName(this, tr("Export COBie"),
            QDir::homePath() + QStringLiteral("/model.xlsx"), tr("Excel workbook (*.xlsx)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("export_cobie", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Export COBie"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("COBie written to %1").arg(QDir::toNativeSeparators(path)));
    });
    QAction* importResults = file->addAction(tr("Import analysis &results...")); // W9.4
    importResults->setObjectName(QStringLiteral("actionImportResults"));
    importResults->setToolTip(tr("Read member results from a JSON file and store them on the elements"));
    connect(importResults, &QAction::triggered, this, [this] {
        const QString path = QFileDialog::getOpenFileName(this, tr("Import analysis results"),
            QDir::homePath(), tr("JSON files (*.json)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("import_results", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Import analysis results"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Results imported: %n element(s)", nullptr, r.value("count").toInt()));
    });
    QAction* exportSaf = file->addAction(tr("Export &SAF...")); // W9.3
    exportSaf->setObjectName(QStringLiteral("actionExportSaf"));
    exportSaf->setToolTip(tr("Export the columns, beams and members as SAF JSON"));
    connect(exportSaf, &QAction::triggered, this, [this] {
        const QString path = QFileDialog::getSaveFileName(this, tr("Export SAF"),
            QDir::homePath() + QStringLiteral("/model.saf"), tr("SAF JSON (*.saf *.json)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("export_saf", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Export SAF"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("SAF written to %1").arg(QDir::toNativeSeparators(path)));
    });
    QAction* importGbxml = file->addAction(tr("Import &gbXML...")); // W9.1
    importGbxml->setObjectName(QStringLiteral("actionImportGbxml"));
    importGbxml->setToolTip(tr("Create rooms from a gbXML file's spaces"));
    connect(importGbxml, &QAction::triggered, this, [this] {
        const QString path = QFileDialog::getOpenFileName(this, tr("Import gbXML"),
            QDir::homePath(), tr("gbXML file (*.xml)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("import_gbxml", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Import gbXML"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Rooms imported: %n", nullptr, r.value("count").toInt()));
    });
    QAction* importSaf = file->addAction(tr("Import &SAF...")); // W9.3
    importSaf->setObjectName(QStringLiteral("actionImportSaf"));
    importSaf->setToolTip(tr("Create columns and beams from a SAF file"));
    connect(importSaf, &QAction::triggered, this, [this] {
        const QString path = QFileDialog::getOpenFileName(this, tr("Import SAF"),
            QDir::homePath(), tr("SAF JSON (*.saf *.json)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("import_saf", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Import SAF"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Structural members imported: %n", nullptr, r.value("count").toInt()));
    });
    QAction* validateCobie = file->addAction(tr("Validate &COBie...")); // W9.2
    validateCobie->setObjectName(QStringLiteral("actionValidateCobie"));
    validateCobie->setToolTip(tr("Check a COBie workbook's required sheets, columns and keys"));
    connect(validateCobie, &QAction::triggered, this, [this] {
        const QString path = QFileDialog::getOpenFileName(this, tr("Validate COBie"),
            QDir::homePath(), tr("Excel workbook (*.xlsx)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("validate_cobie", {path});
        if (!r.value("ok").toBool()) {
            QStringList errors;
            for (const QJsonValue& v : r.value("errors").toArray())
                errors << v.toString();
            showError(tr("COBie validation"), errors.join(QLatin1Char('\n')));
            return;
        }
        m_status->showMessage(tr("COBie workbook is valid"));
    });
    QAction* exportImage = file->addAction(tr("Export &image...")); // D146: a high-resolution render
    exportImage->setObjectName(QStringLiteral("actionExportImage"));
    exportImage->setToolTip(tr("Render the active view to a PNG or JPEG at the size you choose"));
    connect(exportImage, &QAction::triggered, this, &MainWindow::exportImageDialog);
    QAction* importMesh = file->addAction(tr("Import &mesh...")); // general mesh import
    importMesh->setObjectName(QStringLiteral("actionImportMesh"));
    importMesh->setToolTip(tr("Import an OBJ, STL, PLY, COLLADA, glTF or FBX mesh as an object on a level"));
    connect(importMesh, &QAction::triggered, this, [this] { importMeshDialog(); });
    QAction* importCloud = file->addAction(tr("Import point c&loud...")); // D125
    importCloud->setObjectName(QStringLiteral("actionImportPointCloud"));
    importCloud->setToolTip(tr("Import a scan (XYZ, PTS, CSV or uncompressed LAS) as a visible object on a level"));
    connect(importCloud, &QAction::triggered, this, [this] { importPointCloudDialog(); });
    QAction* linkModel = file->addAction(tr("Link &model...")); // D117: an external reference
    linkModel->setObjectName(QStringLiteral("actionLinkModel"));
    linkModel->setToolTip(tr("Show another IFC file in this project as a read-only reference"));
    connect(linkModel, &QAction::triggered, this, &MainWindow::linkModelDialog);
    QAction* saveTemplate = file->addAction(tr("Save as &template..."));
    saveTemplate->setObjectName(QStringLiteral("actionSaveAsTemplate"));
    connect(saveTemplate, &QAction::triggered, this, &MainWindow::saveAsTemplateDialog);
    // D92: Save version also in the File menu (the shortcut stays on the Versions menu's action).
    QAction* saveVersionFile = file->addAction(tr("Save &version..."));
    saveVersionFile->setObjectName(QStringLiteral("actionSaveVersionFile"));
    saveVersionFile->setToolTip(tr("Save the current state as a new version (same as the Versions menu)"));
    connect(saveVersionFile, &QAction::triggered, this, &MainWindow::saveVersionDialog);
    file->addSeparator();
    QAction* settingsAction = file->addAction(tr("Project se&ttings..."));
    settingsAction->setObjectName(QStringLiteral("actionProjectSettings"));
    connect(settingsAction, &QAction::triggered, this, &MainWindow::projectSettingsDialog);
    file->addSeparator();
    QAction* geo = file->addAction(tr("Geo&referencing...")); // survey point, rotation, CRS, true north
    geo->setObjectName(QStringLiteral("actionGeoreferencing"));
    geo->setToolTip(tr("The survey point, project rotation, projected CRS and true north"));
    connect(geo, &QAction::triggered, this, &MainWindow::georefDialog);
    QAction* info = file->addAction(tr("Project &info..."));
    info->setObjectName(QStringLiteral("actionProjectInfo"));
    connect(info, &QAction::triggered, this, &MainWindow::projectInfoDialog);
    QAction* pdf = file->addAction(tr("Export sheet as &PDF..."));
    pdf->setObjectName(QStringLiteral("actionExportSheetPdf"));
    connect(pdf, &QAction::triggered, this, [this] { exportSheetDialog(true); });
    QAction* allPdf = file->addAction(tr("Export &all sheets as PDF..."));
    allPdf->setObjectName(QStringLiteral("actionExportAllSheetsPdf"));
    allPdf->setToolTip(tr("Publish every sheet as a separate PDF in one folder"));
    connect(allPdf, &QAction::triggered, this, &MainWindow::exportAllSheetsDialog);
    QAction* setPdf = file->addAction(tr("Publish sheet &set...")); // D172
    setPdf->setObjectName(QStringLiteral("actionPublishSheetSet"));
    setPdf->setToolTip(tr("Publish a chosen set of sheets (or save the choice as a named set)"));
    connect(setPdf, &QAction::triggered, this, &MainWindow::publishSheetSetDialog);
    QAction* svgExport = file->addAction(tr("Export sheet as S&VG..."));
    svgExport->setObjectName(QStringLiteral("actionExportSheetSvg"));
    connect(svgExport, &QAction::triggered, this, [this] { exportSheetDialog(false); });
    QAction* dxfExport = file->addAction(tr("Export &DXF..."));
    dxfExport->setObjectName(QStringLiteral("actionExportDxf"));
    dxfExport->setToolTip(tr("Drawings and sheets to DXF files, several at once"));
    connect(dxfExport, &QAction::triggered, this, &MainWindow::exportDxfDialog);
    QAction* shareWeb = file->addAction(tr("Share as &web page...")); // D215
    shareWeb->setObjectName(QStringLiteral("actionShareWebPage"));
    shareWeb->setToolTip(tr("Save a sheet as a self-contained HTML page with pan and zoom"));
    connect(shareWeb, &QAction::triggered, this, [this] {
        QStringList numbers;
        for (const auto& v : bridge("sheets").value("sheets").toArray())
            numbers << v.toObject().value("number").toString();
        if (numbers.isEmpty()) {
            m_status->showMessage(tr("No sheets yet: add one in the Sheets panel"));
            return;
        }
        bool ok = false;
        const QString number = QInputDialog::getItem(this, tr("Share as web page"), tr("Sheet:"), numbers,
                                                     0, false, &ok);
        if (!ok || number.isEmpty())
            return;
        const QString path = QFileDialog::getSaveFileName(this, tr("Share as web page"), QString(),
            tr("Web page (*.html)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("export_web", {number, path});
        if (!r.value("ok").toBool()) {
            showError(tr("Share as web page"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("Web page written: %1").arg(QDir::toNativeSeparators(path)));
    });
    addUnderlayActions(file); // D85: Place underlay..., Underlays... (Underlays.cpp)
    QAction* schedule = file->addAction(tr("&Room schedule..."));
    schedule->setObjectName(QStringLiteral("actionRoomSchedule"));
    connect(schedule, &QAction::triggered, this, &MainWindow::roomScheduleDialog);
    QAction* roomColors = file->addAction(tr("Room &colours...")); // W12.1
    roomColors->setObjectName(QStringLiteral("actionRoomColors"));
    roomColors->setToolTip(tr("Fill each room by its name or number on plans"));
    connect(roomColors, &QAction::triggered, this, &MainWindow::roomColorsCommand);
    QAction* areaPlan = file->addAction(tr("&Area plan...")); // D182
    areaPlan->setObjectName(QStringLiteral("actionAreaPlan"));
    areaPlan->setToolTip(tr("Gross and rentable areas of the active level, with each room"));
    connect(areaPlan, &QAction::triggered, this, &MainWindow::areaPlanDialog);
    QAction* areaBoundaries = file->addAction(tr("Area &boundaries...")); // W12.2
    areaBoundaries->setObjectName(QStringLiteral("actionAreaBoundaries"));
    areaBoundaries->setToolTip(tr("Mark closed polylines as area boundaries, tag them and see scheme totals"));
    connect(areaBoundaries, &QAction::triggered, this, &MainWindow::areaBoundariesCommand);
    QAction* schedules = file->addAction(tr("Sc&hedules..."));
    schedules->setObjectName(QStringLiteral("actionSchedules"));
    schedules->setToolTip(tr("Doors, windows, walls, slabs, columns, beams, rooms or your own schedules, with quantities"));
    connect(schedules, &QAction::triggered, this, [this] { openSchedules(); });
    QAction* quantitySheets = file->addAction(tr("&Quantity sheets...")); // D395
    quantitySheets->setObjectName(QStringLiteral("actionQuantitySheets"));
    quantitySheets->setToolTip(tr("The bill of quantities on sheets: counts, lengths, surfaces and volumes, materials and rooms"));
    connect(quantitySheets, &QAction::triggered, this, &MainWindow::quantitySheetsCommand);
    QAction* keySchedules = file->addAction(tr("&Key schedules...")); // W5.4
    keySchedules->setObjectName(QStringLiteral("actionKeySchedules"));
    keySchedules->setToolTip(tr("Named keys that assign shared property values to selected elements"));
    connect(keySchedules, &QAction::triggered, this, &MainWindow::keySchedulesCommand);
    file->addSeparator();
    file->addSeparator();
    QAction* quit = file->addAction(tr("&Quit"));
    quit->setShortcut(QKeySequence::Quit);
    connect(quit, &QAction::triggered, this, &QWidget::close);

    QMenu* editMenu = m_menuBar->addMenu(tr("&Edit"));
    m_undo = editMenu->addAction(tr("&Undo"));
    m_undo->setObjectName(QStringLiteral("actionUndo"));
    m_undo->setShortcut(QKeySequence::Undo);
    m_undo->setEnabled(false);
    connect(m_undo, &QAction::triggered, this, [this] {
        afterEdit(bridge("undo"));
        refreshLibraryListing(); // D100: saved versions come and go with undo; D101: project objects too
    });
    m_redo = editMenu->addAction(tr("&Redo"));
    m_redo->setObjectName(QStringLiteral("actionRedo"));
    m_redo->setShortcuts({QKeySequence(Qt::CTRL | Qt::Key_Y), QKeySequence(Qt::CTRL | Qt::SHIFT | Qt::Key_Z)});
    m_redo->setEnabled(false);
    connect(m_redo, &QAction::triggered, this, [this] {
        afterEdit(bridge("redo"));
        refreshLibraryListing();
    });
    editMenu->addSeparator();
    QAction* del = editMenu->addAction(tr("&Delete"));
    del->setObjectName(QStringLiteral("actionDelete"));
    del->setShortcut(QKeySequence::Delete);
    connect(del, &QAction::triggered, this, &MainWindow::deleteSelection);
    QAction* solidCut = editMenu->addAction(tr("Solid &cut (target with tool)"));
    solidCut->setObjectName(QStringLiteral("actionSolidCut"));
    solidCut->setToolTip(tr("Select two or more elements: the first is cut with the others"));
    connect(solidCut, &QAction::triggered, this, [this] { solidOperate(QStringLiteral("DIFFERENCE")); });
    QAction* solidIntersect = editMenu->addAction(tr("Solid &intersection (target with tool)"));
    solidIntersect->setObjectName(QStringLiteral("actionSolidIntersect"));
    solidIntersect->setToolTip(tr("Select two or more elements: keep only what they share"));
    connect(solidIntersect, &QAction::triggered, this, [this] { solidOperate(QStringLiteral("INTERSECTION")); });
    QAction* solidUnion = editMenu->addAction(tr("Solid &union (target with tools)"));
    solidUnion->setObjectName(QStringLiteral("actionSolidUnion"));
    solidUnion->setToolTip(tr("Select two or more elements: join them into the first"));
    connect(solidUnion, &QAction::triggered, this, [this] { solidOperate(QStringLiteral("UNION")); });
    QAction* solidSets = editMenu->addAction(tr("Solid operation on selection &sets..."));
    solidSets->setObjectName(QStringLiteral("actionSolidSets"));
    solidSets->setToolTip(tr("Apply a cut, intersection or union to all members of a saved selection set"));
    connect(solidSets, &QAction::triggered, this, &MainWindow::solidBatchFromSets);
    editMenu->addSeparator();
    // Slice 17: Archicad's Edit menu and shortcuts.
    auto editAction = [&](const QString& text, const char* name, const QKeySequence& key, auto slot) {
        QAction* a = editMenu->addAction(text);
        a->setObjectName(QLatin1String(name));
        if (!key.isEmpty())
            a->setShortcut(key);
        connect(a, &QAction::triggered, this, slot);
        return a;
    };
    editAction(tr("&Copy"), "actionCopy", QKeySequence::Copy, [this] { copyToClipboard(); });
    // D97: Archicad's Pick Up / Inject Parameters (the eyedropper and the syringe).
    editAction(tr("Pick &up settings"), "actionPickUp", QKeySequence(Qt::CTRL | Qt::ALT | Qt::Key_C),
        [this] { pickUpSettings(); });
    editAction(tr("&Inject settings"), "actionInject", QKeySequence(Qt::CTRL | Qt::ALT | Qt::Key_V),
        [this] { injectSettings(); });
    editAction(tr("&Paste"), "actionPaste", QKeySequence::Paste, [this] { paste(); });
    editAction(tr("D&uplicate"), "actionDuplicate", QKeySequence(Qt::CTRL | Qt::Key_D), [this] { duplicateSelection(); });
    editAction(tr("&Mirror"), "actionMirror", QKeySequence(Qt::CTRL | Qt::Key_M), [this](bool on) { setTool(on ? Tool::Mirror : Tool::None); })
        ->setToolTip(tr("Mirror the selection: click two points of the mirror line (hold Ctrl on the second click to mirror a copy)"));
    editAction(tr("Multi&ply..."), "actionMultiply", QKeySequence(Qt::CTRL | Qt::Key_U), [this] { multiplyDialog(); });
    editAction(tr("&Align..."), "actionAlign", QKeySequence(), [this] { alignDialog(); }); // D154
    editAction(tr("El&evate..."), "actionElevate", QKeySequence(), [this] { elevateDialog(); }) // D159
        ->setToolTip(tr("Move the selection up or down without changing its plan position"));
    editAction(tr("&Lock selection"), "actionLock", QKeySequence(), [this] { setSelectionLocked(true); }) // D160
        ->setToolTip(tr("Stop the selected elements from being moved, deleted or resized"));
    editAction(tr("&Unlock selection"), "actionUnlock", QKeySequence(), [this] { setSelectionLocked(false); }) // D160
        ->setToolTip(tr("Allow the selected elements to be moved, deleted and resized again"));
    editAction(tr("&Group"), "actionGroup", QKeySequence(), [this] { groupSelection(false); }) // D162
        ->setToolTip(tr("Group the selection so it moves and deletes as one unit"));
    editAction(tr("&Ungroup"), "actionUngroup", QKeySequence(), [this] { groupSelection(true); }) // D162
        ->setToolTip(tr("Break the selection's groups"));
    editAction(tr("&Offset..."), "actionOffset", QKeySequence(), [this] { offsetDialog(); });
    editAction(tr("Resi&ze..."), "actionResize", QKeySequence(), [this] { // D98: Archicad's Resize
        if (m_selection.isEmpty()) {
            m_status->showMessage(tr("Select what to resize first"));
            return;
        }
        bool ok = false;
        const double factor = QInputDialog::getDouble(this, tr("Resize"),
            tr("Scale factor (lengths and positions, about the selection's middle; thicknesses and door sizes stay):"),
            1.0, 0.01, 100.0, 3, &ok);
        if (ok)
            resizeSelection(factor);
    })->setToolTip(tr("Scale the selection: walls, slabs and 2D shapes take new lengths, other elements move"));
    editAction(tr("&Fillet/Chamfer..."), "actionFillet", QKeySequence(), [this] { filletDialog(); }) // D98
        ->setToolTip(tr("Round or cut the corners of the selected slabs, polylines and fills, or of two walls meeting at a corner"));
    // D78: selection tools (Archicad's Find & Select; Revit's Select All Instances).
    editMenu->addSeparator();
    editAction(tr("Select &similar"), "actionSelectSimilar", QKeySequence(Qt::CTRL | Qt::SHIFT | Qt::Key_A),
        [this] { selectSimilar(m_prefs.selectSimilarScope()); })
        ->setToolTip(tr("Select every element sharing the selected element's class and predefined type, its type object or its class (Edit ▸ Preferences)"));
    editAction(tr("Select all of this c&lass"), "actionSelectClass", QKeySequence(), [this] { selectSimilar(QStringLiteral("class")); })
        ->setToolTip(tr("Select every element of the selected elements' IFC classes"));
    QAction* marquee = editAction(tr("&Marquee selection"), "actionMarqueeSelection", QKeySequence(),
        [this](bool on) {
            Viewport::setMarqueeSelection(on);
            m_status->showMessage(on ? tr("Marquee: drag a rectangle to select everything it touches")
                                     : tr("Marquee selection off"));
        });
    marquee->setCheckable(true);
    marquee->setToolTip(tr("Drag a rectangle that selects every element it touches, including hidden ones"));
    editAction(tr("Select &all"), "actionSelectAll", QKeySequence::SelectAll, [this] { selectAll(); })
        ->setToolTip(tr("With a creation tool active, selects that tool's elements; otherwise everything"));
    editAction(tr("&Find && Select..."), "actionFindSelect", QKeySequence(Qt::CTRL | Qt::Key_F), [this] {
        findSelectPanel();
        m_dock->raisePanel(QStringLiteral("findselect"));
    });

    editMenu->addSeparator();
    QAction* prefsAction = editMenu->addAction(tr("&Preferences..."));
    prefsAction->setObjectName(QStringLiteral("actionPreferences"));
    prefsAction->setShortcut(QKeySequence::Preferences);
    prefsAction->setMenuRole(QAction::PreferencesRole);
    connect(prefsAction, &QAction::triggered, this, &MainWindow::preferencesDialog);

    QMenu* view = m_menuBar->addMenu(tr("&View"));
    m_viewMenu = view;
    QAction* planView = view->addAction(tr("&Plan view"));
    planView->setObjectName(QStringLiteral("actionPlanView"));
    planView->setShortcut(Qt::Key_P);
    connect(planView, &QAction::triggered, this, [this] { setPlanView(true); });
    view->addSeparator();
    QAction* freePlane = view->addAction(tr("Free work &plane..."));
    freePlane->setObjectName(QStringLiteral("actionFreeWorkPlane"));
    freePlane->setToolTip(tr("Draw and snap at a height independent of the active level"));
    connect(freePlane, &QAction::triggered, this, &MainWindow::editWorkPlane);
    QAction* levelPlane = view->addAction(tr("Use &level work plane"));
    levelPlane->setObjectName(QStringLiteral("actionUseLevelWorkPlane"));
    connect(levelPlane, &QAction::triggered, this, [this] {
        bridge("set_work_plane", {QString::number(workPlaneZ()), QStringLiteral("false"),
            QString::number(workPlaneAngle()), QStringLiteral("0"), QStringLiteral("0")});
        applyWorkPlane();
        saveViewWorkPlane();
        m_status->showMessage(tr("Drawing on the active level"));
    });
    QAction* rotatePlane = view->addAction(tr("Work plane &rotation..."));
    rotatePlane->setObjectName(QStringLiteral("actionWorkPlaneRotation"));
    rotatePlane->setToolTip(tr("Rotate the plan and the drawing/snapping frame; geometry follows the clicks"));
    connect(rotatePlane, &QAction::triggered, this, &MainWindow::editWorkPlaneRotation);
    QAction* tiltPlane = view->addAction(tr("Work plane &tilt...")); // D219
    tiltPlane->setObjectName(QStringLiteral("actionWorkPlaneTilt"));
    tiltPlane->setToolTip(tr("Tilt the drawing/snapping plane about a horizontal axis (0-85 degrees)"));
    connect(tiltPlane, &QAction::triggered, this, &MainWindow::editWorkPlaneTilt);
    QAction* guideLine = view->addAction(tr("Add &guide line...")); // D202
    guideLine->setObjectName(QStringLiteral("actionAddGuideLine"));
    guideLine->setToolTip(tr("A permanent construction guide line the drawing tools snap to"));
    connect(guideLine, &QAction::triggered, this, [this] {
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Guide line"));
        auto* form = new QFormLayout(&dialog);
        auto number = [&](double value) {
            auto* box = new LengthSpinBox(&dialog);
            box->setRange(-1e6, 1e6);
            box->setValue(value);
            return box;
        };
        auto* x1 = number(0.0);
        auto* y1 = number(0.0);
        auto* x2 = number(10.0);
        auto* y2 = number(0.0);
        form->addRow(tr("From x:"), x1);
        form->addRow(tr("From y:"), y1);
        form->addRow(tr("To x:"), x2);
        form->addRow(tr("To y:"), y2);
        auto* guideButtons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
        form->addRow(guideButtons);
        connect(guideButtons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
        connect(guideButtons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
        if (dialog.exec() != QDialog::Accepted)
            return;
        const QJsonObject r = bridge("add_guide", {QString::number(x1->value()), QString::number(y1->value()),
                                                   QString::number(x2->value()), QString::number(y2->value())});
        if (!r.value("ok").toBool()) {
            showError(tr("Guide line"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("Guide line added"));
    });
    QAction* clearGuides = view->addAction(tr("Clear guide &lines")); // D202
    clearGuides->setObjectName(QStringLiteral("actionClearGuideLines"));
    clearGuides->setToolTip(tr("Remove every permanent guide line"));
    connect(clearGuides, &QAction::triggered, this, [this] {
        const QJsonObject r = bridge("clear_guides");
        if (!r.value("ok").toBool()) {
            showError(tr("Clear guide lines"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("Guide lines cleared"));
    });
    QAction* view3D = view->addAction(tr("&3D view"));
    view3D->setObjectName(QStringLiteral("action3DView"));
    view3D->setShortcut(Qt::Key_3);
    connect(view3D, &QAction::triggered, this, [this] { setPlanView(false); });
    QAction* elevations = view->addAction(tr("Create floor plans and &elevations"));
    elevations->setObjectName(QStringLiteral("actionCreateDrawings"));
    elevations->setToolTip(tr("Add a floor plan for every level and the North, South, East and West elevations the model is missing"));
    connect(elevations, &QAction::triggered, this, [this] {
        const QJsonObject r = bridge("create_drawings");
        if (!r.value("ok").toBool()) {
            m_status->showMessage(tr("Could not add them: %1").arg(r.value("error").toString()));
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("%n drawing(s) added", nullptr, r.value("created").toInt()));
    });
    QAction* threeDDocument = view->addAction(tr("3D &document...")); // D137
    threeDDocument->setObjectName(QStringLiteral("actionCreate3DDocument"));
    threeDDocument->setToolTip(tr("Add an axonometric drawing of the model from the active 3D view's direction"));
    connect(threeDDocument, &QAction::triggered, this, [this] {
        if (!m_viewport || m_viewport->isPlanView()) {
            m_status->showMessage(tr("Switch to the 3D view first: its direction frames the document"));
            return;
        }
        const gp_Dir d = m_viewport->currentViewDirection(), u = m_viewport->currentViewUp();
        const QJsonArray direction{d.X(), d.Y(), d.Z()}, up{u.X(), u.Y(), u.Z()};
        const QJsonObject r = bridge("create_3d",
            {QString::fromUtf8(QJsonDocument(direction).toJson(QJsonDocument::Compact)),
             QString::fromUtf8(QJsonDocument(up).toJson(QJsonDocument::Compact)), QString()});
        if (!r.value("ok").toBool()) {
            showError(tr("3D document"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("3D document added: %1").arg(r.value("name").toString()));
    });
    QAction* drawingScale = view->addAction(tr("Drawing &scale...")); // D138
    drawingScale->setObjectName(QStringLiteral("actionDrawingScale"));
    drawingScale->setToolTip(tr("Set the active drawing's scale; coarser drawings leave out small furnishings"));
    connect(drawingScale, &QAction::triggered, this, [this] {
        const QString key = currentViewKey();
        if (!m_drawingViews.contains(key)) {
            m_status->showMessage(tr("Open a drawing first: its scale is what this sets"));
            return;
        }
        int current = 100;
        for (const auto& v : bridge("drawings").value("drawings").toArray())
            if (v.toObject().value("guid").toString() == key)
                current = v.toObject().value("scale").toInt(100);
        bool ok = false;
        const int scale = QInputDialog::getInt(this, tr("Drawing scale"), tr("Scale 1:"),
                                               current, 1, 1000, 1, &ok);
        if (!ok)
            return;
        const QJsonObject r = bridge("set_drawing_scale", {key, QString::number(scale)});
        if (!r.value("ok").toBool()) {
            showError(tr("Drawing scale"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        regenerateDrawing(key);
        m_status->showMessage(tr("Drawing scale 1:%1").arg(scale));
    });
    QAction* drawingCrop = view->addAction(tr("Crop &drawing...")); // D190
    drawingCrop->setObjectName(QStringLiteral("actionCropDrawing"));
    drawingCrop->setToolTip(tr("Crop the active drawing to a rectangle of the page (paper millimetres)"));
    connect(drawingCrop, &QAction::triggered, this, &MainWindow::cropDrawingDialog);
    QAction* viewFilters = view->addAction(tr("&View filters...")); // W5.9
    viewFilters->setObjectName(QStringLiteral("actionViewFilters"));
    viewFilters->setToolTip(tr("Named filters that hide matching elements in a drawing"));
    connect(viewFilters, &QAction::triggered, this, &MainWindow::viewFiltersCommand);
    QAction* scopeBoxes = view->addAction(tr("&Scope boxes...")); // W5.5
    scopeBoxes->setObjectName(QStringLiteral("actionScopeBoxes"));
    scopeBoxes->setToolTip(tr("Named 3D boxes that keep only their elements in a drawing"));
    connect(scopeBoxes, &QAction::triggered, this, &MainWindow::scopeBoxesCommand);
    QAction* annotationCrop = view->addAction(tr("Annotation &crop...")); // W5.7
    annotationCrop->setObjectName(QStringLiteral("actionAnnotationCrop"));
    annotationCrop->setToolTip(tr("Crop only the active drawing's tags and symbols"));
    connect(annotationCrop, &QAction::triggered, this, &MainWindow::annotationCropDialog);
    QAction* clearDrawingCropAction = view->addAction(tr("Clear drawing crop")); // D190
    clearDrawingCropAction->setObjectName(QStringLiteral("actionClearDrawingCrop"));
    clearDrawingCropAction->setToolTip(tr("Show the whole drawing again"));
    connect(clearDrawingCropAction, &QAction::triggered, this, &MainWindow::clearDrawingCrop);
    QAction* through = view->addAction(tr("Select &hidden elements too"));
    through->setObjectName(QStringLiteral("actionSelectThrough"));
    through->setCheckable(true);
    through->setToolTip(tr("Box selection also takes elements hidden behind others (same as holding Alt while dragging)"));
    connect(through, &QAction::toggled, this, [this](bool on) {
        for (ViewHost* h : std::as_const(m_hosts))
            h->viewport()->setSelectThrough(on);
    });
    QAction* linesOnly = view->addAction(tr("&Lines only"));
    linesOnly->setObjectName(QStringLiteral("actionLinesOnly"));
    linesOnly->setShortcut(Qt::Key_L);
    linesOnly->setCheckable(true);
    linesOnly->setToolTip(tr("Show the model as a line drawing (hidden lines removed), e.g. for plans"));
    connect(linesOnly, &QAction::toggled, m_viewport, &Viewport::setLinesOnly);
    // D96: Archicad's 3D styles: a white model (surfaces white, contours and glass kept) and sun shadows.
    QAction* white = view->addAction(tr("&White model"));
    white->setObjectName(QStringLiteral("actionWhiteModel"));
    white->setCheckable(true);
    white->setToolTip(tr("Show every surface white, as a study model (the contours and glass stay)"));
    connect(white, &QAction::toggled, m_viewport, &Viewport::setWhiteModel);
    QAction* sketchStyle = view->addAction(tr("S&ketch style")); // D206
    sketchStyle->setObjectName(QStringLiteral("actionSketchStyle"));
    sketchStyle->setCheckable(true);
    sketchStyle->setToolTip(tr("Paper-and-pencil style: paper surfaces and dark contours"));
    connect(sketchStyle, &QAction::toggled, m_viewport, &Viewport::setSketch);
    QAction* xray = view->addAction(tr("&X-ray")); // D206
    xray->setObjectName(QStringLiteral("actionXray"));
    xray->setCheckable(true);
    xray->setToolTip(tr("See through the surfaces so every edge reads"));
    connect(xray, &QAction::toggled, m_viewport, &Viewport::setXray);
    QAction* shadows = view->addAction(tr("Sun s&hadows"));
    shadows->setObjectName(QStringLiteral("actionShadows"));
    shadows->setCheckable(true);
    shadows->setToolTip(tr("The sun casts shadows in the 3D views"));
    connect(shadows, &QAction::toggled, m_viewport, &Viewport::setShadows);
    QAction* sunAction = view->addAction(tr("S&un...")); // D96: Archicad's Sun settings
    sunAction->setObjectName(QStringLiteral("actionSun"));
    sunAction->setToolTip(tr("Where the sun is: an azimuth and altitude, or a place, date and time"));
    connect(sunAction, &QAction::triggered, this, &MainWindow::sunDialog);
    QAction* sunAnimation = view->addAction(tr("Sun &animation...")); // D198
    sunAnimation->setObjectName(QStringLiteral("actionSunAnimation"));
    sunAnimation->setToolTip(tr("Render the active view frame by frame as the sun moves over a time range"));
    connect(sunAnimation, &QAction::triggered, this, &MainWindow::sunAnimationDialog);
    QAction* walkthrough = view->addAction(tr("&Walkthrough...")); // D249
    walkthrough->setObjectName(QStringLiteral("actionWalkthrough"));
    walkthrough->setToolTip(tr("Place cameras along a path through the model, preview it and render a video"));
    connect(walkthrough, &QAction::triggered, this, &MainWindow::walkthroughDialog);
    QAction* trueWeights = view->addAction(tr("&True line weights"));
    trueWeights->setObjectName(QStringLiteral("actionTrueLineWeights"));
    trueWeights->setCheckable(true);
    trueWeights->setChecked(m_prefs.trueLineWeights());
    trueWeights->setToolTip(tr("Draw lines as thick as their pens (otherwise every line is thin)"));
    connect(trueWeights, &QAction::toggled, this, &MainWindow::setTrueLineWeights);
    view->addSeparator();
    QAction* fit = view->addAction(tr("&Fit all"));
    fit->setShortcut(Qt::Key_F);
    connect(fit, &QAction::triggered, this, [this] { m_viewport->fitAll(); });
    // D98: Archicad's Zoom to Selection.
    QAction* fitSelection = view->addAction(tr("&Zoom to selection"));
    fitSelection->setObjectName(QStringLiteral("actionZoomToSelection"));
    fitSelection->setShortcut(QKeySequence(Qt::CTRL | Qt::SHIFT | Qt::Key_F));
    connect(fitSelection, &QAction::triggered, this, [this] {
        if (!m_selection.isEmpty())
            m_viewport->fitTo(m_selection);
        else
            m_viewport->fitAll();
    });
    QAction* proposals = view->addAction(tr("Agent &proposals"));
    proposals->setObjectName(QStringLiteral("actionAgentProposals"));
    proposals->setToolTip(tr("Show the agent proposal bar again, even after hiding it"));
    connect(proposals, &QAction::triggered, this, [this] {
        m_proposalBar->showAgain();
        if (m_proposalBar->isHidden() || m_proposalBar->currentTask().isEmpty())
            m_status->showMessage(tr("There is no agent proposal waiting for review"));
    });
    // D98: Archicad's construction grid (Grids & Background): shown in plans, snapped to on request.
    m_gridShow = view->addAction(tr("Construction &grid"));
    m_gridShow->setObjectName(QStringLiteral("actionConstructionGrid"));
    m_gridShow->setCheckable(true);
    m_gridShow->setChecked(m_prefs.value(QStringLiteral("grid_show")).toBool(true));
    connect(m_gridShow, &QAction::toggled, this, [this](bool on) {
        m_prefs.setValue(QStringLiteral("grid_show"), on);
        m_prefs.save();
        refreshConstructionGrid();
    });
    m_gridSnap = view->addAction(tr("Grid &snap"));
    m_gridSnap->setObjectName(QStringLiteral("actionGridSnap"));
    m_gridSnap->setCheckable(true);
    m_gridSnap->setShortcut(QKeySequence(Qt::ALT | Qt::Key_G));
    m_gridSnap->setToolTip(tr("Free points jump to the construction grid's lines"));
    m_gridSnap->setIcon(themedIcon(QStringLiteral("grid")));
    m_gridSnap->setChecked(m_prefs.value(QStringLiteral("grid_snap")).toBool(false));
    connect(m_gridSnap, &QAction::toggled, this, [this](bool on) {
        m_prefs.setValue(QStringLiteral("grid_snap"), on);
        m_prefs.save();
        refreshConstructionGrid();
        m_status->showMessage(on ? tr("Grid snap on") : tr("Grid snap off"));
    });
    if (m_status) { // D98: grid snap in reach, as in Archicad's status bar (or added with the strip)
        m_gridSnap->setIconText(tr("Grid snap"));
        m_status->addToggle(m_gridSnap);
    }
    QAction* gridOptions = view->addAction(tr("Grid &options..."));
    gridOptions->setObjectName(QStringLiteral("actionGridOptions"));
    connect(gridOptions, &QAction::triggered, this, &MainWindow::gridOptionsDialog);
    // D98: Archicad's Go to story above/below.
    QAction* up = view->addAction(tr("Level a&bove"));
    up->setObjectName(QStringLiteral("actionLevelUp"));
    up->setShortcut(QKeySequence(Qt::CTRL | Qt::Key_Up));
    connect(up, &QAction::triggered, this, [this] {
        if (!m_levels->step(1))
            m_status->showMessage(tr("This is the top level"));
    });
    QAction* down = view->addAction(tr("Level be&low"));
    down->setObjectName(QStringLiteral("actionLevelDown"));
    down->setShortcut(QKeySequence(Qt::CTRL | Qt::Key_Down));
    connect(down, &QAction::triggered, this, [this] {
        if (!m_levels->step(-1))
            m_status->showMessage(tr("This is the bottom level"));
    });
    { // D98: Archicad's Trace & Reference: another level's plan, faint, under the active one.
        QMenu* trace = view->addMenu(tr("&Trace reference"));
        trace->setObjectName(QStringLiteral("menuTrace"));
        auto* group = new QActionGroup(trace);
        const std::pair<const char*, QString> modes[] = {{"actionTraceOff", QString()},
            {"actionTraceBelow", QStringLiteral("below")}, {"actionTraceAbove", QStringLiteral("above")}};
        const QString labels[] = {tr("&Off"), tr("Level &below"), tr("Level &above")};
        for (int i = 0; i < 3; ++i) {
            QAction* a = trace->addAction(labels[i]);
            a->setObjectName(QLatin1String(modes[i].first));
            a->setData(modes[i].second);
            a->setCheckable(true);
            a->setChecked(i == 0);
            group->addAction(a);
            connect(a, &QAction::triggered, this, [this, mode = modes[i].second] { setTraceMode(mode); });
        }
        m_traceTimer = new QTimer(this);
        m_traceTimer->setSingleShot(true);
        m_traceTimer->setInterval(600);
        connect(m_traceTimer, &QTimer::timeout, this, [this] {
            m_traceCache.clear();
            refreshUnderlays();
        });
    }
    // D98: Archicad's special snap points: a wall's divisions and a distance from its ends.
    QAction* special = view->addAction(tr("Special snap &points..."));
    special->setObjectName(QStringLiteral("actionSpecialSnapPoints"));
    special->setToolTip(tr("Snap to equal divisions of walls and to a distance from their ends"));
    connect(special, &QAction::triggered, this, [this] {
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Special snap points"));
        auto* form = new QFormLayout(&dialog);
        auto* divisions = new QSpinBox(&dialog);
        divisions->setObjectName(QStringLiteral("snapDivisions"));
        divisions->setRange(2, 50);
        divisions->setSpecialValueText(tr("Off (middle only)"));
        divisions->setValue(std::max(2, m_prefs.value(QStringLiteral("snap_divisions")).toInt(2)));
        form->addRow(tr("Divide walls into:"), divisions);
        auto* distance = new LengthSpinBox(&dialog);
        distance->setObjectName(QStringLiteral("snapDistance"));
        distance->setRange(0.0, 100.0);
        distance->setSpecialValueText(tr("Off"));
        distance->setValue(m_prefs.value(QStringLiteral("snap_distance")).toDouble(0.0));
        form->addRow(tr("Distance from the ends:"), distance);
        auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
        connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
        connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
        form->addRow(buttons);
        if (dialog.exec() == QDialog::Accepted)
            setSpecialSnapPoints(divisions->value(), distance->value());
    });
    { // D76: preset views and perspective for the active view (the view cube lives in Viewport).
        QMenu* views = view->addMenu(tr("&Views"));
        views->setObjectName(QStringLiteral("menuViews"));
        for (const StandardView& sv : standardViews()) {
            QAction* a = views->addAction(standardViewLabel(sv.orientation));
            a->setObjectName(QStringLiteral("actionView") + QLatin1String(sv.id));
            a->setShortcut(sv.shortcut);
            connect(a, &QAction::triggered, this, [this, o = sv.orientation] {
                if (m_viewport)
                    m_viewport->setStandardView(o);
            });
            if (sv.orientation == V3d_Xpos)
                views->addSeparator();
        }
        views->addSeparator();
        QAction* home = views->addAction(tr("&Home view"));
        home->setObjectName(QStringLiteral("actionHomeView"));
        home->setShortcut(Qt::Key_Home);
        home->setToolTip(tr("The default isometric view, fitted (the house beside the view cube)"));
        connect(home, &QAction::triggered, this, [this] {
            if (m_viewport)
                m_viewport->homeView();
        });
        // D92: the user can make the current view the home view (kept in the preferences).
        QAction* setHome = views->addAction(tr("Set current view as &home"));
        setHome->setObjectName(QStringLiteral("actionSetHomeView"));
        setHome->setToolTip(tr("The Home view button and shortcut turn to this direction from now on"));
        connect(setHome, &QAction::triggered, this, [this] {
            if (!m_viewport || m_viewport->isPlanView())
                return;
            m_viewport->useCurrentViewAsHome();
            const gp_Dir d = m_viewport->currentViewDirection(), u = m_viewport->currentViewUp();
            m_prefs.setValue(QStringLiteral("home_view"),
                QJsonArray{d.X(), d.Y(), d.Z(), u.X(), u.Y(), u.Z()});
            m_prefs.save();
            m_status->showMessage(tr("The current view is now the home view"));
        });
        QAction* hideInView = view->addAction(tr("&Hide in view")); // W16.1
        hideInView->setObjectName(QStringLiteral("actionHideInView"));
        hideInView->setToolTip(tr("Hide the selected elements in this drawing only"));
        connect(hideInView, &QAction::triggered, this, [this] {
            const QString key = currentViewKey();
            if (!m_drawingViews.contains(key)) {
                showError(tr("Hide in view"), tr("Open a drawing first"));
                return;
            }
            if (m_selection.isEmpty()) {
                m_status->showMessage(tr("Select elements first"));
                return;
            }
            QJsonArray guids;
            for (const QString& guid : m_selection)
                guids.append(guid);
            const QJsonObject r = bridge("set_drawing_hidden",
                {key, QString::fromUtf8(QJsonDocument(guids).toJson(QJsonDocument::Compact)),
                 QStringLiteral("true")});
            if (!r.value("ok").toBool()) {
                showError(tr("Hide in view"), r.value("error").toString());
                return;
            }
            afterEdit(r);
            regenerateDrawing(key);
            m_status->showMessage(tr("%n element(s) hidden in this view", nullptr, guids.size()));
        });
        QAction* showAll = view->addAction(tr("Show &all in view")); // W16.1
        showAll->setObjectName(QStringLiteral("actionShowAllInView"));
        showAll->setToolTip(tr("Show every element hidden in this drawing"));
        connect(showAll, &QAction::triggered, this, [this] {
            const QString key = currentViewKey();
            if (!m_drawingViews.contains(key)) {
                showError(tr("Show all in view"), tr("Open a drawing first"));
                return;
            }
            const QJsonObject r = bridge("clear_drawing_hidden", {key});
            if (!r.value("ok").toBool()) {
                showError(tr("Show all in view"), r.value("error").toString());
                return;
            }
            afterEdit(r);
            regenerateDrawing(key);
            m_status->showMessage(tr("Hidden elements shown"));
        });
        QAction* dependent = views->addAction(tr("New &dependent view...")); // W5.6
        dependent->setObjectName(QStringLiteral("actionDependentView"));
        dependent->setToolTip(tr("A cropped copy that follows its parent view"));
        connect(dependent, &QAction::triggered, this, [this] {
            const QString key = currentViewKey();
            if (!m_drawingViews.contains(key)) {
                showError(tr("Dependent view"), tr("Open a drawing first"));
                return;
            }
            bool ok = false;
            const QString name = QInputDialog::getText(this, tr("Dependent view"), tr("Name:"),
                QLineEdit::Normal, tr("Dependent view"), &ok).trimmed();
            if (!ok || name.isEmpty())
                return;
            const QString crop = QInputDialog::getText(this, tr("Dependent view"),
                tr("Crop (x0, y0, x1, y1 mm), blank to inherit:"),
                QLineEdit::Normal, QString(), &ok).trimmed();
            if (!ok)
                return;
            QJsonArray rect;
            if (!crop.isEmpty()) {
                const QStringList parts = crop.split(QLatin1Char(','));
                bool valid = parts.size() == 4;
                for (const QString& part : parts) {
                    bool numberOk = false;
                    const double value = part.trimmed().toDouble(&numberOk);
                    if (numberOk)
                        rect.append(value);
                    else
                        valid = false;
                }
                if (!valid) {
                    showError(tr("Dependent view"), tr("The crop needs four numbers: x0, y0, x1, y1"));
                    return;
                }
            }
            const QJsonObject r = bridge("create_dependent_view",
                {key, name, QString::fromUtf8(QJsonDocument(rect).toJson(QJsonDocument::Compact))});
            if (!r.value("ok").toBool()) {
                showError(tr("Dependent view"), r.value("error").toString());
                return;
            }
            afterEdit(r);
            openDrawing(r.value("guid").toString());
            m_status->showMessage(tr("Dependent view created"));
        });
        QMenu* detailMenu = view->addMenu(tr("&Detail level")); // W1.8
        detailMenu->setObjectName(QStringLiteral("menuDetailLevel"));
        const auto addDetail = [this, detailMenu](const QString& label, const QString& level,
                                                  const QString& name) {
            QAction* action = detailMenu->addAction(label);
            action->setObjectName(name);
            connect(action, &QAction::triggered, this, [this, level] {
                const QString key = currentViewKey();
                if (!m_drawingViews.contains(key)) {
                    showError(tr("Detail level"), tr("Open a drawing first"));
                    return;
                }
                const QJsonObject r = bridge("set_drawing_detail", {key, level});
                if (!r.value("ok").toBool()) {
                    showError(tr("Detail level"), r.value("error").toString());
                    return;
                }
                afterEdit(r);
                regenerateDrawing(key);
                m_status->showMessage(tr("Detail level: %1")
                    .arg(level.isEmpty() ? tr("All") : level));
            });
        };
        addDetail(tr("&Coarse"), QStringLiteral("coarse"), QStringLiteral("actionDetailCoarse"));
        addDetail(tr("&Medium"), QStringLiteral("medium"), QStringLiteral("actionDetailMedium"));
        addDetail(tr("&Fine"), QStringLiteral("fine"), QStringLiteral("actionDetailFine"));
        detailMenu->addSeparator();
        addDetail(tr("&All"), QString(), QStringLiteral("actionDetailAll"));
        QAction* walk = view->addAction(tr("&Walk mode")); // D152
    walk->setObjectName(QStringLiteral("actionWalkMode"));
    walk->setCheckable(true);
    walk->setShortcut(QKeySequence(Qt::SHIFT | Qt::Key_W));
    walk->setToolTip(tr("First-person walk: WASD moves, Q/E up and down, drag to look, Esc exits"));
    connect(walk, &QAction::toggled, this, [this, walk](bool on) {
        if (on && (!m_viewport || m_viewport->isPlanView())) {
            m_status->showMessage(tr("Walk mode needs a 3D view"));
            walk->setChecked(false);
            return;
        }
        if (m_viewport)
            m_viewport->setWalkMode(on);
        if (on)
            m_status->showMessage(tr("Walk mode: WASD moves, Q/E up/down, drag to look, Esc exits"));
    });
    connect(view, &QMenu::aboutToShow, this, [this, walk] {
        walk->setChecked(m_viewport && m_viewport->isWalkMode());
    });
    QAction* split = view->addAction(tr("Split view side by side")); // D153
    split->setObjectName(QStringLiteral("actionSplitView"));
    split->setShortcut(QKeySequence(Qt::CTRL | Qt::Key_Backslash));
    split->setToolTip(tr("Open another viewport of this view beside it; each keeps its own camera and cuts"));
    connect(split, &QAction::triggered, this, &MainWindow::splitView);
    QAction* perspective = view->addAction(tr("P&erspective"));
        perspective->setObjectName(QStringLiteral("actionPerspective"));
        perspective->setCheckable(true);
        perspective->setShortcut(QKeySequence(Qt::SHIFT | Qt::Key_P));
        perspective->setToolTip(tr("Show this 3D view in perspective instead of parallel projection (plans stay parallel)"));
        connect(perspective, &QAction::triggered, this, [this, perspective] {
            if (m_viewport && !m_viewport->isPlanView())
                m_viewport->setPerspective(!m_viewport->isPerspective());
            perspective->setChecked(m_viewport && m_viewport->isPerspective());
        });
        // Each view keeps its own camera: the check follows the active one. (Plan views ignore both.)
        connect(view, &QMenu::aboutToShow, this, [this, perspective] {
            perspective->setChecked(m_viewport && m_viewport->isPerspective());
        });
    }
    { // D131: named desktop layouts (workspaces), kept in the user preferences.
        QMenu* workspaces = view->addMenu(tr("&Workspaces"));
        workspaces->setObjectName(QStringLiteral("menuWorkspaces"));
        connect(workspaces, &QMenu::aboutToShow, this, [this, workspaces] {
            while (!workspaces->actions().isEmpty())
                workspaces->removeAction(workspaces->actions().first());
            QAction* saveWorkspace = workspaces->addAction(tr("&Save current layout..."));
            saveWorkspace->setObjectName(QStringLiteral("actionSaveWorkspace"));
            connect(saveWorkspace, &QAction::triggered, this, [this] {
                bool ok = false;
                const QString name = QInputDialog::getText(this, tr("Save workspace"), tr("Name:"),
                    QLineEdit::Normal, QString(), &ok).trimmed();
                if (!ok || name.isEmpty())
                    return;
                m_prefs.saveWorkspace(name, m_dock->saveLayout());
                const bool saved = m_prefs.save();
                m_status->showMessage(saved ? tr("Workspace \"%1\" saved").arg(name)
                                            : tr("The workspace was applied but the preferences could not be saved"));
            });
            QAction* deleteWorkspace = workspaces->addAction(tr("&Delete workspace..."));
            deleteWorkspace->setObjectName(QStringLiteral("actionDeleteWorkspace"));
            connect(deleteWorkspace, &QAction::triggered, this, [this] {
                const QStringList names = m_prefs.workspaces().keys();
                if (names.isEmpty())
                    return;
                bool ok = false;
                const QString name = QInputDialog::getItem(this, tr("Delete workspace"), tr("Workspace:"),
                    names, 0, false, &ok);
                if (!ok || name.isEmpty())
                    return;
                m_prefs.deleteWorkspace(name);
                m_prefs.save();
                m_status->showMessage(tr("Workspace \"%1\" deleted").arg(name));
            });
            workspaces->addSeparator();
            const QJsonObject all = m_prefs.workspaces();
            if (all.isEmpty()) {
                QAction* none = workspaces->addAction(tr("(no saved workspaces)"));
                none->setEnabled(false);
                return;
            }
            for (const QString& name : all.keys()) {
                QAction* apply = workspaces->addAction(name);
                const QByteArray state = QByteArray::fromBase64(all.value(name).toString().toLatin1());
                connect(apply, &QAction::triggered, this, [this, name, state] {
                    m_dock->restoreLayout(state);
                    m_dock->dropStaleViews();
                    m_status->showMessage(tr("Workspace \"%1\"").arg(name));
                });
            }
        });
    }
    { // D135: show or hide each toolbar; the choice is kept in the user preferences.
        QMenu* toolbars = view->addMenu(tr("&Toolbars"));
        toolbars->setObjectName(QStringLiteral("menuToolbars"));
        connect(toolbars, &QMenu::aboutToShow, this, [this, toolbars] {
            while (!toolbars->actions().isEmpty())
                toolbars->removeAction(toolbars->actions().first());
            if (ads::CDockWidget* tools = m_dock->manager()->findDockWidget(QStringLiteral("tools"))) { // D407
                toolbars->addAction(tools->toggleViewAction());
                toolbars->addAction(m_customizeTools);
                toolbars->addSeparator();
            }
            bool any = false;
            for (QToolBar* bar : findChildren<QToolBar*>()) {
                const QString name = bar->objectName();
                if (name.isEmpty())
                    continue;
                any = true;
                QAction* toggle = toolbars->addAction(bar->windowTitle());
                toggle->setObjectName(QStringLiteral("actionToolbar") + name);
                toggle->setCheckable(true);
                toggle->setChecked(bar->isVisible());
                connect(toggle, &QAction::toggled, this, [this, bar, name](bool shown) {
                    bar->setVisible(shown);
                    m_prefs.setToolbarVisible(name, shown);
                    m_prefs.save();
                });
            }
            if (!any) {
                QAction* none = toolbars->addAction(tr("(no toolbars)"));
                none->setEnabled(false);
            }
        });
    }
    view->addSeparator();
    QAction* hide = view->addAction(tr("&Hide selected"));
    hide->setObjectName(QStringLiteral("actionHideSelected"));
    hide->setShortcut(Qt::Key_H);
    connect(hide, &QAction::triggered, this, [this] { m_viewport->setHidden(m_viewport->selectedGuids(), true); });
    QAction* isolate = view->addAction(tr("&Isolate selected"));
    isolate->setObjectName(QStringLiteral("actionIsolateSelected"));
    isolate->setShortcut(Qt::Key_I);
    connect(isolate, &QAction::triggered, this, [this] {
        const QStringList selected = m_viewport->selectedGuids();
        if (!selected.isEmpty())
            m_viewport->isolate(selected);
    });
    QAction* showAll = view->addAction(tr("&Show all"));
    showAll->setObjectName(QStringLiteral("actionShowAll"));
    showAll->setShortcut(Qt::SHIFT | Qt::Key_H);
    connect(showAll, &QAction::triggered, m_viewport, &Viewport::showAll);
    view->addSeparator();
    m_planCut = view->addAction(tr("&Plan cut"));
    m_planCut->setObjectName(QStringLiteral("actionPlanCut"));
    m_planCut->setCheckable(true);
    m_planCut->setShortcut(Qt::Key_C);
    connect(m_planCut, &QAction::toggled, this, &MainWindow::applyCuts);
    m_sectionBox = view->addAction(tr("Section &box"));
    m_sectionBox->setObjectName(QStringLiteral("actionSectionBox"));
    m_sectionBox->setCheckable(true);
    m_sectionBox->setShortcut(Qt::Key_B);
    connect(m_sectionBox, &QAction::toggled, this, [this](bool on) {
        if (!on) {
            setSectionBox(Bnd_Box());
            return;
        }
        Bnd_Box box = m_viewport->boundsOf(m_viewport->selectedGuids());
        if (box.IsVoid()) {
            m_status->showMessage(tr("Select something first: the section box is drawn around it"));
            setSectionBox(Bnd_Box());
            return;
        }
        box.Enlarge(0.1);
        setSectionBox(box);
    });
    // D134: crop the active view to a rectangle (a plan's crop region).
    QAction* cropRegion = view->addAction(tr("Crop &region..."));
    cropRegion->setObjectName(QStringLiteral("actionCropRegion"));
    cropRegion->setToolTip(tr("Keep only what lies inside a rectangle in the active view"));
    connect(cropRegion, &QAction::triggered, this, &MainWindow::cropRegionDialog);
    QAction* clearCrop = view->addAction(tr("Clear crop re&gion"));
    clearCrop->setObjectName(QStringLiteral("actionClearCropRegion"));
    connect(clearCrop, &QAction::triggered, this, &MainWindow::clearCropRegion);
    QAction* viewRange = view->addAction(tr("View ran&ge..."));
    viewRange->setObjectName(QStringLiteral("actionViewRange"));
    viewRange->setToolTip(tr("The active view's cut height and how far below its level it shows"));
    connect(viewRange, &QAction::triggered, this, &MainWindow::viewRangeDialog);
    QAction* clearRange = view->addAction(tr("Clear view ran&ge"));
    clearRange->setObjectName(QStringLiteral("actionClearViewRange"));
    connect(clearRange, &QAction::triggered, this, &MainWindow::clearViewRange);
    // D186: view templates: named snapshots of the layer state, drawing scale and purpose.
    QAction* saveViewTemplate = view->addAction(tr("Save view &template..."));
    saveViewTemplate->setObjectName(QStringLiteral("actionSaveViewTemplate"));
    saveViewTemplate->setToolTip(tr("Save the current layer state, drawing scale and purpose under a name"));
    connect(saveViewTemplate, &QAction::triggered, this, [this] {
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("Save view template"), tr("Name:"),
                                                   QLineEdit::Normal, QString(), &ok);
        if (!ok || name.trimmed().isEmpty())
            return;
        const QJsonObject r = bridge("save_view_template", {name.trimmed()});
        if (!r.value("ok").toBool()) {
            showError(tr("View template"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("View template \"%1\" saved").arg(name.trimmed()));
    });
    m_viewTemplatesMenu = view->addMenu(tr("View &templates"));
    m_viewTemplatesMenu->setObjectName(QStringLiteral("menuViewTemplates"));
    connect(m_viewTemplatesMenu, &QMenu::aboutToShow, this, [this] {
        m_viewTemplatesMenu->clear();
        const QJsonArray templates = bridge("view_templates").value("templates").toArray();
        if (templates.isEmpty()) {
            m_viewTemplatesMenu->addAction(tr("No saved templates"))->setEnabled(false);
            return;
        }
        for (const auto& value : templates) {
            const QString name = value.toObject().value("name").toString();
            m_viewTemplatesMenu->addAction(name, this, [this, name] {
                const QJsonObject r = bridge("apply_view_template", {name});
                if (!r.value("ok").toBool()) {
                    showError(tr("View template"), r.value("error").toString());
                    return;
                }
                m_settings = bridge("project_settings").value("settings").toObject();
                refreshLayers();
                applyGraphics(bridge("graphics_state"));
                m_status->showMessage(tr("View template \"%1\" applied").arg(name));
            });
        }
        m_viewTemplatesMenu->addSeparator();
        m_viewTemplatesMenu->addAction(tr("Delete template..."), this, [this] {
            const QJsonArray list = bridge("view_templates").value("templates").toArray();
            QStringList names;
            for (const auto& value : list)
                names << value.toObject().value("name").toString();
            if (names.isEmpty())
                return;
            bool ok = false;
            const QString name = QInputDialog::getItem(this, tr("Delete view template"), tr("Template:"),
                                                       names, 0, false, &ok);
            if (!ok)
                return;
            bridge("delete_view_template", {name});
            m_status->showMessage(tr("View template \"%1\" deleted").arg(name));
        });
    });
    // D95: cut planes of any direction (Archicad's 3D Cutaway).
    m_cutPlanesMenu = view->addMenu(tr("Cut &planes"));
    m_cutPlanesMenu->setObjectName(QStringLiteral("menuCutPlanes"));
    auto cutAction = [this](const char* name, const QString& text, auto slot) {
        QAction* a = m_cutPlanesMenu->addAction(text);
        a->setObjectName(QLatin1String(name));
        connect(a, &QAction::triggered, this, slot);
        return a;
    };
    cutAction("actionCutVertical", tr("&Vertical cut"), [this] { startCutTool(CutTool::Vertical); });
    cutAction("actionCutHorizontal", tr("&Horizontal cut..."), [this] { horizontalCutDialog(); });
    cutAction("actionCutOblique", tr("&Oblique cut..."), [this] { startCutTool(CutTool::Oblique); });
    cutAction("actionCutFromFace", tr("From a &face"), [this] { startCutTool(CutTool::Face); });
    m_cutPlanesMenu->addSeparator();
    cutAction("actionCutPlanesPanel", tr("Cut planes &panel..."), [this] { m_dock->raisePanel(QStringLiteral("cutplanes")); });

    // D73: pens, line types, element styles, visibility, overrides, layer combinations and purposes.
    QMenu* graphics = m_menuBar->addMenu(tr("&Graphics"));
    auto editor = [this, graphics](const char* name, const QString& text, auto make) {
        QAction* a = graphics->addAction(text);
        a->setObjectName(QLatin1String(name));
        connect(a, &QAction::triggered, this, [this, make] {
            std::unique_ptr<GraphicsDialog> dialog(make(bridge("graphics_tables")));
            lockProtected(*dialog, QStringLiteral("graphics"));
            if (dialog->exec() != QDialog::Accepted)
                return;
            if (const QJsonObject c = dialog->changes(); !c.isEmpty())
                setGraphics(QString::fromUtf8(QJsonDocument(c).toJson(QJsonDocument::Compact)));
        });
        return a;
    };
    editor("actionPenSets", tr("&Pen sets..."), [this](const QJsonObject& r) { return new PenSetsDialog(r, this); });
    editor("actionLineTypes", tr("&Line types..."), [this](const QJsonObject& r) { return new LineTypesDialog(r, this); });
    editor("actionElementStyles", tr("&Element styles..."), [this](const QJsonObject& r) { return new ElementStylesDialog(r, this); });
    QAction* attributes = graphics->addAction(tr("&Attribute manager...")); // office standards between projects
    attributes->setObjectName(QStringLiteral("actionAttributeManager"));
    attributes->setToolTip(tr("Export or import pens, line types, styles, layers and materials"));
    connect(attributes, &QAction::triggered, this, &MainWindow::attributesDialog);
    graphics->addSeparator();
    // D96: Archicad's element attributes (Surfaces, Building Materials, Composites), one dialog.
    auto materials = [this, graphics](const char* name, const QString& text, MaterialsEdits::Kind kind) {
        QAction* a = graphics->addAction(text);
        a->setObjectName(QLatin1String(name));
        connect(a, &QAction::triggered, this, [this, kind] { materialsDialog(kind); });
    };
    materials("actionBuildingMaterials", tr("Building &materials..."), MaterialsEdits::Materials);
    materials("actionSurfaces", tr("&Surfaces..."), MaterialsEdits::Surfaces);
    materials("actionComposites", tr("&Composites..."), MaterialsEdits::Composites);
    QAction* standard = graphics->addAction(tr("Add standard materials"));
    standard->setObjectName(QStringLiteral("actionStandardMaterials"));
    connect(standard, &QAction::triggered, this, [this] { materialsCommand("add_standard_materials", tr("Standard materials added")); });
    QAction* purge = graphics->addAction(tr("Purge unused materials"));
    purge->setObjectName(QStringLiteral("actionPurgeMaterials"));
    connect(purge, &QAction::triggered, this, [this] { materialsCommand("purge_materials", tr("Unused materials removed")); });
    graphics->addSeparator();
    editor("actionVisibilitySets", tr("&Visibility sets..."), [this](const QJsonObject& r) { return new VisibilitySetsDialog(r, this); });
    editor("actionOverrides", tr("Graphic &overrides..."), [this](const QJsonObject& r) { return new OverridesDialog(r, this); });
    editor("actionRenovationFilters", tr("&Renovation filters..."), [this](const QJsonObject& r) { return new RenovationFiltersDialog(r, this); });
    editor("actionRenovationStyles", tr("Renovation &styles..."), [this](const QJsonObject& r) { return new RenovationStylesDialog(r, this); });
    editor("actionLayerCombinations", tr("Layer &combinations..."), [this](const QJsonObject& r) {
        const QStringList layers = bridge("layer_members").value("layers").toObject().keys();
        return new LayerCombinationsDialog(r, layers, QStringList(m_hiddenLayers.begin(), m_hiddenLayers.end()),
            QStringList(m_lockedLayers.begin(), m_lockedLayers.end()), this);
    });
    graphics->addSeparator();
    editor("actionPurposes", tr("P&urposes..."), [this](const QJsonObject& r) { return new PurposesDialog(r, this); });
    m_graphicsMenu = graphics;
    QMenu* help = m_menuBar->addMenu(tr("&Help"));
    m_helpMenu = help;
    QAction* shortcuts = help->addAction(tr("&Keyboard shortcuts"));
    shortcuts->setObjectName(QStringLiteral("actionKeyboardShortcuts"));
    shortcuts->setShortcut(QKeySequence::HelpContents);
    shortcuts->setToolTip(tr("Show every command and its shortcut"));
    connect(shortcuts, &QAction::triggered, this, [this] {
        ShortcutsDialog dialog(this);
        dialog.exec();
    });
    QAction* pluginsAction = help->addAction(tr("P&lugins...")); // D212
    pluginsAction->setObjectName(QStringLiteral("actionPlugins"));
    pluginsAction->setToolTip(tr("Python add-ons in the app's plugins folder: list, reload or open it"));
    connect(pluginsAction, &QAction::triggered, this, [this] {
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Plugins"));
        auto* layout = new QVBoxLayout(&dialog);
        auto* folder = new QLabel(&dialog);
        folder->setTextInteractionFlags(Qt::TextSelectableByMouse);
        layout->addWidget(folder);
        auto* list = new QListWidget(&dialog);
        layout->addWidget(list);
        auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
        auto* reload = buttons->addButton(tr("Reload"), QDialogButtonBox::ActionRole);
        auto* install = buttons->addButton(tr("Install..."), QDialogButtonBox::ActionRole);
        auto* toggle = buttons->addButton(tr("Enable/Disable"), QDialogButtonBox::ActionRole);
        auto* open = buttons->addButton(tr("Open folder"), QDialogButtonBox::ActionRole);
        layout->addWidget(buttons);
        auto show = [&] {
            const QJsonObject state = bridge("verify_plugins");
            folder->setText(bridge("plugins_folder").value("folder").toString());
            list->clear();
            for (const auto& v : state.value("plugins").toArray()) {
                const QJsonObject p = v.toObject();
                QString label = p.value("name").toString();
                const QString version = p.value("version").toString();
                if (!version.isEmpty())
                    label += QStringLiteral(" ") + version;
                label += p.value("enabled").toBool() ? tr(" — enabled") : tr(" — disabled");
                if (!p.value("verified").toBool())
                    label += tr(" — unverified");
                auto* item = new QListWidgetItem(label, list);
                item->setData(Qt::UserRole, p.value("name").toString());
                item->setData(Qt::UserRole + 1, p.value("enabled").toBool());
                const QString error = p.value("error").toString();
                if (!error.isEmpty())
                    item->setToolTip(error);
                if (!p.value("verified").toBool())
                    item->setForeground(QColor(160, 40, 40));
            }
        };
        connect(install, &QPushButton::clicked, &dialog, [&] {
            const QString path = QFileDialog::getOpenFileName(this, tr("Install plugin"),
                QDir::homePath(), tr("Python plugin (*.py)"));
            if (path.isEmpty())
                return;
            const QJsonObject r = bridge("install_plugin", {path});
            if (!r.value("ok").toBool())
                return showError(tr("Install plugin"), r.value("error").toString());
            bridge("load_plugins");
            show();
            m_status->showMessage(tr("Plugin installed"));
        });
        connect(toggle, &QPushButton::clicked, &dialog, [&] {
            auto* item = list->currentItem();
            if (item == nullptr)
                return;
            const QJsonObject r = bridge("set_plugin_enabled",
                {item->data(Qt::UserRole).toString(),
                 item->data(Qt::UserRole + 1).toBool() ? QStringLiteral("false") : QStringLiteral("true")});
            if (!r.value("ok").toBool())
                return showError(tr("Plugins"), r.value("error").toString());
            bridge("load_plugins");
            show();
        });
        connect(reload, &QPushButton::clicked, &dialog, [&] {
            const QJsonObject r = bridge("load_plugins");
            show();
            const int failed = int(r.value("errors").toArray().size());
            if (failed)
                m_status->showMessage(tr("%n plugin(s) failed; hover the red rows", nullptr, failed));
        });
        connect(open, &QPushButton::clicked, &dialog, [&] {
            QDesktopServices::openUrl(QUrl::fromLocalFile(folder->text()));
        });
        connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
        show();
        dialog.exec();
    });
    const QJsonObject pluginStart = bridge("load_plugins");
    for (const auto& v : pluginStart.value("errors").toArray()) {
        const QJsonObject p = v.toObject();
        m_status->showMessage(tr("Plugin %1 failed: %2").arg(p.value("name").toString(), p.value("error").toString()));
    }
    QAction* connectAgent = help->addAction(tr("Connect an AI &agent..."));
    connectAgent->setObjectName(QStringLiteral("actionConnectAgent"));
    connect(connectAgent, &QAction::triggered, this, &MainWindow::connectAgentDialog);
    help->addSeparator();
    QAction* about = help->addAction(tr("&About NicBim"));
    connect(about, &QAction::triggered, this, &MainWindow::showAbout);
}

void MainWindow::buildDocks()
{
    // D71: the panels are tabs in one area on the right (it can auto-hide or float).
    m_history = new HistoryPanel(this);
    m_layersPanel = new LayersPanel(this);
    m_cutPlanesPanel = new CutPlanesPanel(this);
    m_drawingsPanel = new DrawingsPanel(this);
    m_sheetsPanel = new SheetsPanel(this);
    m_assistant = new AssistantPanel(this);
    m_assistant->setConfigProvider([this] { return assistantConfig(); });
    m_dock->addPanel(QStringLiteral("tree"), tr("Model"), m_tree);
    m_dock->addPanel(QStringLiteral("properties"), tr("Properties"), m_properties);
    m_dock->addPanel(QStringLiteral("layers"), tr("Layers"), m_layersPanel);
    m_dock->addPanel(QStringLiteral("cutplanes"), tr("Cut planes"), m_cutPlanesPanel);
    m_dock->addPanel(QStringLiteral("history"), tr("History"), m_history);
    connect(m_cutPlanesPanel, &CutPlanesPanel::addVerticalRequested, this, [this] { startCutTool(CutTool::Vertical); });
    connect(m_cutPlanesPanel, &CutPlanesPanel::addHorizontalRequested, this, &MainWindow::horizontalCutDialog);
    connect(m_cutPlanesPanel, &CutPlanesPanel::addObliqueRequested, this, [this] { startCutTool(CutTool::Oblique); });
    connect(m_cutPlanesPanel, &CutPlanesPanel::addFaceRequested, this, [this] { startCutTool(CutTool::Face); });
    connect(m_cutPlanesPanel, &CutPlanesPanel::enabledChanged, this, &MainWindow::setCutPlaneEnabled);
    connect(m_cutPlanesPanel, &CutPlanesPanel::visibleChanged, this, &MainWindow::setCutPlaneVisible);
    connect(m_cutPlanesPanel, &CutPlanesPanel::offsetChanged, this, &MainWindow::setCutPlaneOffset);
    connect(m_cutPlanesPanel, &CutPlanesPanel::angleChanged, this, &MainWindow::setCutPlaneAngle);
    connect(m_cutPlanesPanel, &CutPlanesPanel::flipRequested, this, &MainWindow::flipCutPlane);
    connect(m_cutPlanesPanel, &CutPlanesPanel::sectionRequested, this, &MainWindow::createSectionFromCutPlane);
    connect(m_cutPlanesPanel, &CutPlanesPanel::deleteRequested, this, &MainWindow::removeCutPlane);
    connect(m_cutPlanesPanel, &CutPlanesPanel::planeSelected, this, [this](int row) {
        selectCutPlane(row); // -1 clears the translucent rectangle
    });
    m_dock->addPanel(QStringLiteral("drawings"), tr("Drawings"), m_drawingsPanel);
    m_dock->addPanel(QStringLiteral("sheets"), tr("Sheets"), m_sheetsPanel);
    m_dock->addPanel(QStringLiteral("assistant"), tr("Assistant"), m_assistant);
    m_undoPanel = new UndoHistoryPanel(this);
    m_dock->addPanel(QStringLiteral("undo"), tr("Undo history"), m_undoPanel);
    connect(m_undoPanel, &UndoHistoryPanel::jumpRequested, this, &MainWindow::jumpInHistory);
    connect(m_history, &HistoryPanel::compareRequested, this, [this](const QString& a, const QString& b) { compareWith(a, b); });
    connect(m_history, &HistoryPanel::endCompareRequested, this, &MainWindow::endCompare);
    connect(m_history, &HistoryPanel::beforeAfterRequested, this, [this](const QString& guid) {
        if (!m_compareA.isEmpty())
            beforeAfterDialog(guid, m_compareA, m_compareB);
    });
    connect(m_history, &HistoryPanel::versionChecksRequested, this, &MainWindow::showVersionChecks);
    connect(m_history, &HistoryPanel::elementActivated, this, [this](const QString& guid) {
        m_viewport->selectGuids({guid});
        m_tree->selectGuids({guid});
        setSelection({guid});
    });
    connect(m_drawingsPanel, &DrawingsPanel::openRequested, this, [this](const QString& g) { openDrawing(g); });
    connect(m_sheetsPanel, &SheetsPanel::newRequested, this, &MainWindow::newSheetDialog);
    connect(m_sheetsPanel, &SheetsPanel::openRequested, this, [this](const QString& n) { openSheet(n); });
    connect(m_sheetsPanel, &SheetsPanel::placeRequested, this, &MainWindow::placeDrawingDialog);
    connect(m_sheetsPanel, &SheetsPanel::settingsRequested, this, &MainWindow::editSheet);
    connect(m_sheetsPanel, &SheetsPanel::purposeRequested, this, &MainWindow::setSheetPurpose);
    connect(m_sheetsPanel, &SheetsPanel::legendRequested, this, &MainWindow::placeLegend);
    connect(m_sheetsPanel, &SheetsPanel::symbolRequested, this, &MainWindow::placeSheetSymbol); // D87
    connect(m_sheetsPanel, &SheetsPanel::scheduleRequested, this, &MainWindow::placeSchedule);
    connect(m_sheetsPanel, &SheetsPanel::listRequested, this, &MainWindow::placeSheetList);
    connect(m_sheetsPanel, &SheetsPanel::saveTitleBlockTemplateRequested, this, &MainWindow::saveTitleBlockTemplate);
    connect(m_sheetsPanel, &SheetsPanel::applyTitleBlockTemplateRequested, this, &MainWindow::applyTitleBlockTemplate);
    connect(m_sheetsPanel, &SheetsPanel::deleteRequested, this, [this](const QString& n) {
        const QJsonObject r = bridge("delete_sheet", {n});
        if (!r.value("ok").toBool())
            m_status->showMessage(tr("Could not delete it: %1").arg(r.value("error").toString()));
        afterEdit(r);
    });
    connect(m_drawingsPanel, &DrawingsPanel::renameRequested, this, [this](const QString& g, const QString& name) {
        const QJsonObject r = bridge("rename_drawing", {g, name});
        if (!r.value("ok").toBool())
            m_status->showMessage(tr("Could not rename it: %1").arg(r.value("error").toString()));
        afterEdit(r);
    });
    connect(m_drawingsPanel, &DrawingsPanel::deleteRequested, this, [this](const QString& g) {
        if (!confirmDeletePlacedDrawings({g}))
            return;
        const QJsonObject r = bridge("delete_drawing", {g});
        if (!r.value("ok").toBool())
            m_status->showMessage(tr("Could not delete it: %1").arg(r.value("error").toString()));
        afterEdit(r);
    });
    m_dock->raisePanel(QStringLiteral("tree"));
    connect(m_layersPanel, &LayersPanel::visibilityToggled, this, &MainWindow::setLayerVisible);
    connect(m_layersPanel, &LayersPanel::lockToggled, this, &MainWindow::setLayerLocked);
    connect(m_layersPanel, &LayersPanel::activeRequested, this, &MainWindow::setActiveLayer);
    connect(m_layersPanel, &LayersPanel::assignRequested, this, &MainWindow::assignSelectionToLayer);
    connect(m_layersPanel, &LayersPanel::createRequested, this, [this] {
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("New layer"), tr("Layer name:"), QLineEdit::Normal, QString(), &ok);
        if (ok && !name.trimmed().isEmpty())
            createLayer(name.trimmed());
    });
    connect(m_layersPanel, &LayersPanel::deleteRequested, this, [this](const QString& name) {
        const QJsonObject r = bridge("delete_layer", {name});
        if (!r.value("ok").toBool())
            m_status->showMessage(r.value("error").toString());
        m_hiddenLayers.remove(name);
        m_lockedLayers.remove(name);
        afterEdit(r);
    });
    connect(m_layersPanel, &LayersPanel::renameRequested, this, [this](const QString& from, const QString& to) {
        const QJsonObject r = bridge("rename_layer", {from, to});
        if (!r.value("ok").toBool())
            m_status->showMessage(r.value("error").toString());
        else {
            if (m_hiddenLayers.remove(from))
                m_hiddenLayers.insert(to);
            if (m_lockedLayers.remove(from))
                m_lockedLayers.insert(to);
        }
        afterEdit(r);
    });
    connect(m_layersPanel, &LayersPanel::viewRequested, this, &MainWindow::applyView);
    connect(m_layersPanel, &LayersPanel::saveViewRequested, this, [this] {
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("Save view"), tr("View name:"), QLineEdit::Normal, m_currentView, &ok);
        if (ok && !name.trimmed().isEmpty())
            saveView(name.trimmed());
    });
    connect(m_layersPanel, &LayersPanel::deleteViewRequested, this, [this](const QString& name) {
        const QJsonObject r = bridge("delete_view", {name});
        if (m_currentView == name)
            m_currentView.clear();
        afterEdit(r);
    });
}

void MainWindow::buildCutsToolbar()
{
    // D75: in the title bar, after the menus.
    m_levels = new LevelsBar(m_titleBar);
    m_titleBar->addControl(m_levels);
    connect(m_levels, &LevelsBar::addLevelRequested, this, &MainWindow::addLevelDialog);
    connect(m_levels, &LevelsBar::levelsDialogRequested, this, &MainWindow::levelsDialog);
    connect(m_levels, &LevelsBar::newModelRequested, this, [this] {
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("New model"),
            tr("Model name (e.g. Apartment A). Draw it, then place it on levels with Place model:"), QLineEdit::Normal,
            QString(), &ok);
        if (ok && !name.trimmed().isEmpty())
            createModel(name.trimmed());
    });
    connect(m_levels, &LevelsBar::newWorksheetRequested, this, [this] {
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("New worksheet"),
            tr("Worksheet name (e.g. Window details):"), QLineEdit::Normal, QString(), &ok);
        if (ok && !name.trimmed().isEmpty())
            createWorksheet(name.trimmed());
    });
    connect(m_levels, &LevelsBar::renameWorksheetRequested, this, [this](const QString& guid) {
        bool ok = false;
        const QString current = m_levels->activeName();
        const QString name = QInputDialog::getText(this, tr("Rename worksheet"), tr("Name:"), QLineEdit::Normal, current, &ok);
        if (ok && !name.trimmed().isEmpty() && name.trimmed() != current)
            worksheetCommand("rename_worksheet", {guid, name.trimmed()});
    });
    connect(m_levels, &LevelsBar::deleteWorksheetRequested, this, [this](const QString& guid) {
        if (QMessageBox::question(this, tr("Delete worksheet"),
                tr("Delete the worksheet %1 with everything drawn on it? (Undo brings it back.)").arg(m_levels->activeName()))
            == QMessageBox::Yes)
            worksheetCommand("delete_worksheet", {guid});
    });
    connect(m_levels, &LevelsBar::activeStoreyChanged, this, [this](const QString& storey, double elevation) {
        if (ViewHost* host = m_hosts.value(m_dock->current()); host && !host->storey().isEmpty() && host->storey() != storey) {
            openPlanTab(storey); // a plan tab shows one level: another level is another tab
            return;
        }
        updateCutSliderRange();
        applyWorkPlane();
        // A plan tab keeps its level and its camera (D71); only a 3D view put in plan mode follows.
        if (m_viewport->isPlanView() && m_hosts.value(m_dock->current()) && m_hosts.value(m_dock->current())->storey().isEmpty())
            m_viewport->setPlanView(elevation);
        if (m_viewport->isDrawingMode()) {
            m_wallTool->finish();
            m_polygonTool->cancel();
            m_viewport->setDrawingMode(true, workPlaneZ());
            refreshSnapData();
        }
        applyCuts();
        refreshLayers(); // models show only while one is active
        refreshAnnotations(); // each level has its own
        refreshDrawings(); // D98: worksheets show no section or elevation markers
    });
    auto cutButton = [this](QAction* action) {
        auto* b = new QToolButton(m_titleBar);
        b->setDefaultAction(action);
        b->setAutoRaise(true);
        if (action == m_planCut && m_cutPlanesMenu) { // D95: the plan cut button's flyout
            b->setMenu(m_cutPlanesMenu);
            b->setPopupMode(QToolButton::MenuButtonPopup);
            b->setObjectName(QStringLiteral("planCutButton"));
        }
        m_titleBar->addControl(b);
        return b;
    };
    m_cutSeparator = m_titleBar->addControlSeparator();
    m_planCutButton = cutButton(m_planCut);
    m_cutHeight = new LengthSpinBox(m_titleBar);
    m_cutHeight->setObjectName(QStringLiteral("planCutHeight"));
    m_cutHeight->setRange(-1000.0, 10000.0);
    m_cutHeight->setSingleStep(0.1);
    m_cutHeight->setValue(1.2); // typical plan cut height above a floor
    m_cutHeight->setToolTip(tr("Plan cut height"));
    m_cutHeight->setMaximumWidth(fontMetrics().horizontalAdvance(QStringLiteral("-000.00 m")) + 64); // not as wide as -1000..10000
    m_titleBar->addControl(m_cutHeight);
    connect(m_cutHeight, &QDoubleSpinBox::valueChanged, this, [this](double metres) {
        {
            const QSignalBlocker block(m_cutSlider);
            m_cutSlider->setValue(int(std::lround(metres * 100)));
        }
        m_cutLabel->setText(formatLength(metres));
        if (m_planCut->isChecked())
            applyCuts();
        if (!m_assemblyType.isEmpty())
            refreshAnnotations(); // D88: the stairs' break lines are at the cut
    });
    connect(m_cutSlider, &QSlider::valueChanged, this, [this](int centimetres) {
        m_cutHeight->setValue(centimetres / 100.0); // updates the label and the cut
        if (!m_planCut->isChecked())
            m_planCut->setChecked(true); // using the slider means cutting
    });
    m_cutLabel->setText(formatLength(m_cutHeight->value()));
    cutButton(m_sectionBox);
}

void MainWindow::setPlanCutHeight(double metres)
{
    m_cutHeight->setValue(metres);
}

double MainWindow::planCutHeight() const
{
    return m_cutHeight->value();
}

double MainWindow::planCutForLevel(const QString& storey) const
{
    const QJsonObject levels = m_settings.value("plan_cut_levels").toObject();
    if (levels.contains(storey))
        return levels.value(storey).toDouble();
    return m_settings.value("plan_cut_height").toDouble(1.2);
}

// ---------------------------------------------------------------- D95: 3D cut planes

QVector<CutPlane> MainWindow::cutPlanes() const
{
    return m_cuts.value(modelView()).planes;
}

int MainWindow::selectedCutPlane() const
{
    return m_cuts.value(modelView()).selectedPlane;
}

int MainWindow::availableCutPlaneSlots() const
{
    const CutSettings& s = m_cuts[modelView()];
    int limit = modelView()->clipPlaneLimit();
    if (limit <= 0)
        limit = 32; // headless: the driver cannot be asked
    const int room = maxUserPlanes(limit, s.planCut, s.box && !s.bounds.IsVoid(), !s.crop.IsVoid(),
                                   s.viewDepth >= 0.0);
    int used = 0;
    for (const CutPlane& p : s.planes)
        if (p.enabled)
            ++used;
    return std::max(0, room - used);
}

int MainWindow::addCutPlaneTo3D(const CutPlane& plane)
{
    CutSettings& s = m_cuts[modelView()];
    if (availableCutPlaneSlots() <= 0) {
        m_status->showMessage(tr("This view's graphics driver has no clip plane left: turn off or delete another cut plane first"));
        return -1;
    }
    s.planes.push_back(plane);
    s.selectedPlane = int(s.planes.size()) - 1;
    try {
        applyCutsTo(modelView(), s);
    } catch (const Standard_Failure& ex) {
        qWarning("cut plane failed: %s", ex.GetMessageString());
        s.planes.pop_back();
        s.selectedPlane = -1;
        try {
            applyCutsTo(modelView(), s);
        } catch (const Standard_Failure&) {
        }
        return -1;
    }
    if (m_viewport != modelView())
        applyCuts(); // a plan tab keeps its own cut; the 3D view got the new plane
    pushCutPlanesToPanel();
    return s.selectedPlane;
}

bool MainWindow::addVerticalCut(const QPointF& a, const QPointF& b, const QPointF& keep, double baseZ)
{
    if (QLineF(a, b).length() < 1e-6)
        return false;
    const QString name = tr("Vertical cut %1").arg(m_cuts.value(modelView()).planes.size() + 1);
    return addCutPlaneTo3D(verticalCutPlane(name, a, b, keep, baseZ)) >= 0;
}

bool MainWindow::addHorizontalCut(double z)
{
    const QString name = tr("Horizontal cut %1").arg(m_cuts.value(modelView()).planes.size() + 1);
    return addCutPlaneTo3D(horizontalCutPlane(name, z)) >= 0;
}

bool MainWindow::addObliqueCut(const QPointF& a, const QPointF& b, const QPointF& keep, double degrees, double baseZ)
{
    if (QLineF(a, b).length() < 1e-6)
        return false;
    const QString name = tr("Oblique cut %1").arg(m_cuts.value(modelView()).planes.size() + 1);
    return addCutPlaneTo3D(obliqueCutPlane(name, a, b, keep, degrees, baseZ)) >= 0;
}

bool MainWindow::addFaceCut(const gp_Pnt& point, const gp_Dir& normal)
{
    const QString name = tr("Face cut %1").arg(m_cuts.value(modelView()).planes.size() + 1);
    const gp_Pnt eye = point.Translated(gp_Vec(normal) * -10.0); // keep the supplied side
    return addCutPlaneTo3D(faceCutPlane(name, point, normal, eye)) >= 0;
}

bool MainWindow::selectCutPlane(int index)
{
    CutSettings& s = m_cuts[modelView()];
    if (index < -1 || index >= s.planes.size())
        return false;
    s.selectedPlane = index;
    applyCutsTo(modelView(), s);
    pushCutPlanesToPanel();
    return true;
}

bool MainWindow::setCutPlaneEnabled(int index, bool on)
{
    CutSettings& s = m_cuts[modelView()];
    if (index < 0 || index >= s.planes.size())
        return false;
    if (on && !s.planes[index].enabled) { // would the switch fit beside the others?
        int limit = modelView()->clipPlaneLimit();
        if (limit <= 0)
            limit = 32; // headless: the driver cannot be asked
        const int room = maxUserPlanes(limit, s.planCut, s.box && !s.bounds.IsVoid(), !s.crop.IsVoid(),
                                       s.viewDepth >= 0.0);
        int used = 0;
        for (int i = 0; i < s.planes.size(); ++i)
            if (i != index && s.planes[i].enabled)
                ++used;
        if (used + 1 > room) {
            m_status->showMessage(tr("This view's graphics driver has no clip plane left: turn off or delete another cut plane first"));
            pushCutPlanesToPanel();
            return false;
        }
    }
    s.planes[index].enabled = on;
    applyCutsTo(modelView(), s);
    pushCutPlanesToPanel();
    return true;
}

bool MainWindow::setCutPlaneVisible(int index, bool on)
{
    CutSettings& s = m_cuts[modelView()];
    if (index < 0 || index >= s.planes.size())
        return false;
    s.planes[index].visible = on;
    applyCutsTo(modelView(), s);
    pushCutPlanesToPanel();
    return true;
}

bool MainWindow::setCutPlaneOffset(int index, double offset)
{
    CutSettings& s = m_cuts[modelView()];
    if (index < 0 || index >= s.planes.size())
        return false;
    s.planes[index].setOffset(offset);
    applyCutsTo(modelView(), s);
    pushCutPlanesToPanel();
    return true;
}

bool MainWindow::setCutPlaneAngle(int index, double degrees)
{
    CutSettings& s = m_cuts[modelView()];
    if (index < 0 || index >= s.planes.size() || s.planes[index].kind != CutPlane::Kind::Oblique)
        return false;
    s.planes[index].setAngle(degrees);
    applyCutsTo(modelView(), s);
    pushCutPlanesToPanel();
    return true;
}

bool MainWindow::flipCutPlane(int index)
{
    CutSettings& s = m_cuts[modelView()];
    if (index < 0 || index >= s.planes.size())
        return false;
    s.planes[index].flip();
    applyCutsTo(modelView(), s);
    pushCutPlanesToPanel();
    return true;
}

bool MainWindow::removeCutPlane(int index)
{
    CutSettings& s = m_cuts[modelView()];
    if (index < 0 || index >= s.planes.size())
        return false;
    s.planes.remove(index);
    if (s.selectedPlane == index)
        s.selectedPlane = -1;
    else if (s.selectedPlane > index)
        --s.selectedPlane;
    applyCutsTo(modelView(), s);
    pushCutPlanesToPanel();
    return true;
}

void MainWindow::pushCutPlanesToPanel()
{
    if (m_cutPlanesPanel)
        m_cutPlanesPanel->setPlanes(cutPlanes(), selectedCutPlane());
}

void MainWindow::startCutTool(CutTool tool)
{
    if (m_levels->activeStorey().isEmpty()) {
        showError(tr("Cannot cut"), tr("The model has no level. Add a level first."));
        return;
    }
    setTool(Tool::None);
    if (QAction* selectTool = m_toolActions.value(int(Tool::None))) { // the cut tool is not Select
        const QSignalBlocker block(selectTool);
        selectTool->setChecked(false);
    }
    m_cutTool = tool;
    m_sketchFacePick = false; // a cut cancels a pending sketch face pick
    m_cutPoints.clear();
    if (tool == CutTool::Face) {
        m_viewport->setDrawingMode(false);
        m_viewport->setFacePickMode(true);
        m_viewport->setFocus();
        m_status->showMessage(tr("Cut from a face: click a model face; the kept side is away from the camera"));
    } else {
        m_viewport->setFacePickMode(false);
        m_viewport->setDrawingMode(true, workPlaneZ());
        m_viewport->setFocus();
        m_status->showMessage(tool == CutTool::Vertical ? tr("Vertical cut: click where the cut line starts")
                                                         : tr("Oblique cut: click where the cut line starts"));
    }
}

void MainWindow::endCutTool()
{
    m_cutTool = CutTool::None;
    m_cutPoints.clear();
    if (m_viewport) {
        m_viewport->setFacePickMode(false);
        m_viewport->setDrawingMode(false);
    }
    m_status->clearMessage();
}

void MainWindow::cutPlaneClick(const QPointF& p)
{
    m_cutPoints << p;
    if (m_cutPoints.size() == 1) {
        m_status->showMessage(tr("Click where the cut line ends"));
        return;
    }
    if (m_cutPoints.size() == 2) {
        m_status->showMessage(tr("Click the side the cut keeps"));
        return;
    }
    const QPointF a = m_cutPoints[0], b = m_cutPoints[1], keep = m_cutPoints[2];
    m_cutPoints.clear();
    const double z = m_levels->activeElevation();
    bool ok = false;
    if (m_cutTool == CutTool::Vertical) {
        ok = addVerticalCut(a, b, keep, z);
    } else {
        double degrees = 30.0;
        if (!m_quiet) {
            bool accepted = false;
            degrees = QInputDialog::getDouble(this, tr("Oblique cut"), tr("Tilt about the line (degrees):"),
                30.0, -89.0, 89.0, 1, &accepted);
            if (!accepted)
                return;
        }
        ok = addObliqueCut(a, b, keep, degrees, z);
    }
    if (ok) {
        setTool(Tool::None); // one cut, then back to selection (owner feedback)
        m_status->showMessage(tr("Cut added. Select it in the Cut planes panel to move, hide or delete it."));
    } else {
        m_status->showMessage(tr("The cut line is too short, or the view has no clip plane left"));
    }
}

void MainWindow::horizontalCutDialog()
{
    double z = (m_levels ? m_levels->activeElevation() : 0.0) + m_cutHeight->value();
    if (!m_quiet) {
        bool accepted = false;
        z = askLength(this, tr("Horizontal cut"), tr("Height above the project zero:"), z,
            -1000.0, 10000.0, &accepted);
        if (!accepted)
            return;
    }
    if (addHorizontalCut(z))
        m_status->showMessage(tr("Horizontal cut at %1 m").arg(QString::number(z, 'f', 2)));
}

void MainWindow::cropRegionDialog()
{
    if (!m_viewport)
        return;
    CutSettings& settings = m_cuts[m_viewport];
    double x0 = 0.0, y0 = 0.0, x1 = 10.0, y1 = 10.0, z0 = 0.0, z1 = 0.0;
    if (!settings.crop.IsVoid()) {
        settings.crop.Get(x0, y0, z0, x1, y1, z1);
    } else {
        const Bnd_Box bounds = m_viewport->boundsOf({});
        if (!bounds.IsVoid())
            bounds.Get(x0, y0, z0, x1, y1, z1);
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Crop region"));
    auto* form = new QFormLayout(&dialog);
    auto spin = [&](double value) {
        auto* box = new LengthSpinBox(&dialog);
        box->setRange(-1e6, 1e6);
        box->setValue(value);
        return box;
    };
    auto* left = spin(std::min(x0, x1));
    auto* bottom = spin(std::min(y0, y1));
    auto* right = spin(std::max(x0, x1));
    auto* top = spin(std::max(y0, y1));
    form->addRow(tr("Left:"), left);
    form->addRow(tr("Bottom:"), bottom);
    form->addRow(tr("Right:"), right);
    form->addRow(tr("Top:"), top);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    if (right->value() - left->value() < 1e-6 || top->value() - bottom->value() < 1e-6) {
        showError(tr("Crop region"), tr("The crop region needs a positive width and height."));
        return;
    }
    settings.crop = Bnd_Box();
    settings.crop.Update(left->value(), bottom->value(), -1e6, right->value(), top->value(), 1e6);
    applyCutsTo(m_viewport, settings);
    m_status->showMessage(tr("Crop region set"));
}

void MainWindow::clearCropRegion()
{
    auto it = m_cuts.find(m_viewport);
    if (it == m_cuts.end() || it->crop.IsVoid())
        return;
    it->crop = Bnd_Box();
    applyCutsTo(m_viewport, *it);
    m_status->showMessage(tr("Crop region cleared"));
}

void MainWindow::cropDrawingDialog()
{
    const QString key = currentViewKey();
    if (!m_drawingViews.contains(key)) {
        m_status->showMessage(tr("Open a drawing first: its page is what this crops"));
        return;
    }
    double x0 = 0.0, y0 = 0.0, x1 = 0.0, y1 = 0.0;
    for (const auto& v : bridge("drawings").value("drawings").toArray()) {
        const QJsonObject d = v.toObject();
        if (d.value("guid").toString() != key)
            continue;
        const QJsonArray crop = d.value("crop").toArray();
        if (crop.size() == 4) {
            x0 = crop.at(0).toDouble();
            y0 = crop.at(1).toDouble();
            x1 = crop.at(2).toDouble();
            y1 = crop.at(3).toDouble();
        }
    }
    if (x1 <= x0 || y1 <= y0) { // no crop yet: offer the top-left quarter of an A1 page
        x0 = 0.0;
        y0 = 0.0;
        x1 = 594.0;
        y1 = 420.0;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Crop drawing"));
    auto* form = new QFormLayout(&dialog);
    auto spin = [&](double value) {
        auto* box = new QDoubleSpinBox(&dialog);
        box->setRange(-1e6, 1e6);
        box->setDecimals(1);
        box->setSuffix(tr(" mm"));
        box->setValue(value);
        return box;
    };
    auto* left = spin(std::min(x0, x1));
    auto* top = spin(std::min(y0, y1));
    auto* right = spin(std::max(x0, x1));
    auto* bottom = spin(std::max(y0, y1));
    form->addRow(tr("Left:"), left);
    form->addRow(tr("Top:"), top);
    form->addRow(tr("Right:"), right);
    form->addRow(tr("Bottom:"), bottom);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    if (right->value() - left->value() < 1e-6 || bottom->value() - top->value() < 1e-6) {
        showError(tr("Crop drawing"), tr("The crop needs a positive width and height."));
        return;
    }
    const QJsonObject r = bridge("set_drawing_crop",
        {key, QString::number(left->value()), QString::number(top->value()),
         QString::number(right->value()), QString::number(bottom->value())});
    if (!r.value("ok").toBool()) {
        showError(tr("Crop drawing"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    regenerateDrawing(key);
    m_status->showMessage(tr("Drawing cropped"));
}

void MainWindow::annotationCropDialog()
{
    // W5.7: a second crop for the drawing's tags and symbols, in paper millimetres.
    const QString key = currentViewKey();
    if (!m_drawingViews.contains(key)) {
        m_status->showMessage(tr("Open a drawing first: its annotations are what this crops"));
        return;
    }
    double x0 = 0.0, y0 = 0.0, x1 = 0.0, y1 = 0.0;
    for (const auto& v : bridge("drawings").value("drawings").toArray()) {
        const QJsonObject d = v.toObject();
        if (d.value("guid").toString() != key)
            continue;
        const QJsonArray crop = d.value("annotation_crop").toArray();
        if (crop.size() == 4) {
            x0 = crop.at(0).toDouble();
            y0 = crop.at(1).toDouble();
            x1 = crop.at(2).toDouble();
            y1 = crop.at(3).toDouble();
        }
    }
    if (x1 <= x0 || y1 <= y0) { // no annotation crop yet: the top-left quarter of an A1 page
        x0 = 0.0;
        y0 = 0.0;
        x1 = 594.0;
        y1 = 420.0;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Annotation crop"));
    auto* form = new QFormLayout(&dialog);
    auto spin = [&](double value) {
        auto* box = new QDoubleSpinBox(&dialog);
        box->setRange(-1e6, 1e6);
        box->setDecimals(1);
        box->setSuffix(tr(" mm"));
        box->setValue(value);
        return box;
    };
    auto* left = spin(std::min(x0, x1));
    auto* top = spin(std::min(y0, y1));
    auto* right = spin(std::max(x0, x1));
    auto* bottom = spin(std::max(y0, y1));
    form->addRow(tr("Left:"), left);
    form->addRow(tr("Top:"), top);
    form->addRow(tr("Right:"), right);
    form->addRow(tr("Bottom:"), bottom);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    if (right->value() - left->value() < 1e-6 || bottom->value() - top->value() < 1e-6) {
        showError(tr("Annotation crop"), tr("The crop needs a positive width and height."));
        return;
    }
    const QJsonObject r = bridge("set_annotation_crop",
        {key, QString::number(left->value()), QString::number(top->value()),
         QString::number(right->value()), QString::number(bottom->value())});
    if (!r.value("ok").toBool()) {
        showError(tr("Annotation crop"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    regenerateDrawing(key);
    m_status->showMessage(tr("Annotations cropped"));
}

void MainWindow::scopeBoxesCommand()
{
    // W5.5: named 3D boxes; a drawing keeps only the elements inside its box.
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Scope boxes"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* list = new QListWidget(&dialog);
    list->setObjectName(QStringLiteral("scopeBoxList"));
    layout->addWidget(list);
    auto refresh = [this, list] {
        list->clear();
        for (const QJsonValue& v : bridge("scope_boxes").value("scope_boxes").toArray()) {
            const QJsonObject box = v.toObject();
            const QJsonArray lo = box.value("min").toArray();
            const QJsonArray hi = box.value("max").toArray();
            auto* item = new QListWidgetItem(tr("%1  (%2, %3, %4) – (%5, %6, %7)")
                .arg(box.value("name").toString())
                .arg(lo.at(0).toDouble(), 0, 'f', 2).arg(lo.at(1).toDouble(), 0, 'f', 2)
                .arg(lo.at(2).toDouble(), 0, 'f', 2).arg(hi.at(0).toDouble(), 0, 'f', 2)
                .arg(hi.at(1).toDouble(), 0, 'f', 2).arg(hi.at(2).toDouble(), 0, 'f', 2), list);
            item->setData(Qt::UserRole, box.value("id").toString());
        }
    };
    refresh();
    auto* row = new QHBoxLayout;
    auto* fromSelection = new QPushButton(tr("From selection..."), &dialog);
    fromSelection->setObjectName(QStringLiteral("scopeFromSelection"));
    auto* assign = new QPushButton(tr("Assign to view"), &dialog);
    assign->setObjectName(QStringLiteral("scopeAssign"));
    auto* clear = new QPushButton(tr("Clear view scope"), &dialog);
    clear->setObjectName(QStringLiteral("scopeClear"));
    auto* remove = new QPushButton(tr("Delete"), &dialog);
    remove->setObjectName(QStringLiteral("scopeDelete"));
    row->addWidget(fromSelection);
    row->addWidget(assign);
    row->addWidget(clear);
    row->addWidget(remove);
    layout->addLayout(row);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    layout->addWidget(buttons);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(fromSelection, &QPushButton::clicked, &dialog, [this, refresh] {
        if (m_selection.isEmpty()) {
            m_status->showMessage(tr("Select elements to bound the box"));
            return;
        }
        QJsonArray selected;
        for (const QString& guid : m_selection)
            selected.append(guid);
        const QJsonObject b = bridge("selection_bounds",
            {QString::fromUtf8(QJsonDocument(selected).toJson(QJsonDocument::Compact))});
        if (!b.value("ok").toBool()) {
            showError(tr("Scope boxes"), b.value("error").toString());
            return;
        }
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("Scope box"), tr("Name:"),
            QLineEdit::Normal, tr("Scope box"), &ok).trimmed();
        if (!ok || name.isEmpty())
            return;
        const QJsonObject r = bridge("create_scope_box",
            {name,
             QString::fromUtf8(QJsonDocument(b.value("min").toArray()).toJson(QJsonDocument::Compact)),
             QString::fromUtf8(QJsonDocument(b.value("max").toArray()).toJson(QJsonDocument::Compact)),
             QString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Scope boxes"), r.value("error").toString());
            return;
        }
        m_settings = r.value("settings").toObject();
        setWindowModified(isDirty());
        refresh();
    });
    connect(assign, &QPushButton::clicked, &dialog, [this, list] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QString key = currentViewKey();
        if (!m_drawingViews.contains(key)) {
            m_status->showMessage(tr("Open a drawing first"));
            return;
        }
        const QJsonObject r = bridge("assign_scope_box", {key, item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Scope boxes"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        regenerateDrawing(key);
        m_status->showMessage(tr("Drawing scoped"));
    });
    connect(clear, &QPushButton::clicked, &dialog, [this] {
        const QString key = currentViewKey();
        if (!m_drawingViews.contains(key)) {
            m_status->showMessage(tr("Open a drawing first"));
            return;
        }
        const QJsonObject r = bridge("assign_scope_box", {key, QString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Scope boxes"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        regenerateDrawing(key);
        m_status->showMessage(tr("Drawing scope cleared"));
    });
    connect(remove, &QPushButton::clicked, &dialog, [this, list, refresh] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("delete_scope_box", {item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Scope boxes"), r.value("error").toString());
            return;
        }
        m_settings = r.value("settings").toObject();
        setWindowModified(isDirty());
        refresh();
    });
    dialog.exec();
}

void MainWindow::viewFiltersCommand()
{
    // W5.9: named filters that hide matching elements in the active drawing.
    const QString key = currentViewKey();
    const bool drawing = m_drawingViews.contains(key);
    QDialog dialog(this);
    dialog.setWindowTitle(tr("View filters"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* list = new QListWidget(&dialog);
    list->setObjectName(QStringLiteral("viewFilterList"));
    layout->addWidget(list);
    auto refresh = [this, list, key, drawing] {
        const QSignalBlocker block(list);
        const QJsonObject assigned = drawing
            ? bridge("drawing_filters", {key}).value("filters").toObject() : QJsonObject();
        list->clear();
        for (const QJsonValue& v : bridge("view_filters").value("filters").toArray()) {
            const QJsonObject f = v.toObject();
            auto* item = new QListWidgetItem(f.value("name").toString(), list);
            item->setData(Qt::UserRole, f.value("id").toString());
            item->setFlags(item->flags() | Qt::ItemIsUserCheckable);
            item->setCheckState(assigned.value(f.value("id").toString()).toBool() ? Qt::Checked : Qt::Unchecked);
        }
    };
    refresh();
    auto* row = new QHBoxLayout;
    auto* add = new QPushButton(tr("New filter..."), &dialog);
    add->setObjectName(QStringLiteral("viewFilterNew"));
    auto* remove = new QPushButton(tr("Delete"), &dialog);
    remove->setObjectName(QStringLiteral("viewFilterDelete"));
    row->addWidget(add);
    row->addWidget(remove);
    layout->addLayout(row);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    layout->addWidget(buttons);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(list, &QListWidget::itemChanged, &dialog, [this, key, drawing](QListWidgetItem* item) {
        if (!drawing || item == nullptr)
            return;
        const QJsonObject r = bridge("assign_view_filter",
            {key, item->data(Qt::UserRole).toString(),
             item->checkState() == Qt::Checked ? QStringLiteral("true") : QStringLiteral("false")});
        if (!r.value("ok").toBool()) {
            showError(tr("View filters"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        regenerateDrawing(key);
    });
    connect(add, &QPushButton::clicked, &dialog, [this, refresh] {
        QDialog editor(this);
        editor.setWindowTitle(tr("New filter"));
        auto* form = new QFormLayout(&editor);
        auto* name = new QLineEdit(&editor);
        auto* property = new QLineEdit(&editor);
        property->setPlaceholderText(QStringLiteral("Pset_WallCommon.IsExternal"));
        auto* op = new QComboBox(&editor);
        op->addItem(tr("Equals"), QStringLiteral("equals"));
        op->addItem(tr("Contains"), QStringLiteral("contains"));
        op->addItem(tr("True"), QStringLiteral("true"));
        op->addItem(tr("False"), QStringLiteral("false"));
        op->addItem(tr("Exists"), QStringLiteral("exists"));
        op->addItem(tr("Missing"), QStringLiteral("missing"));
        op->addItem(tr("Less than"), QStringLiteral("less"));
        op->addItem(tr("More than"), QStringLiteral("more"));
        auto* value = new QLineEdit(&editor);
        auto* action = new QComboBox(&editor);
        action->setObjectName(QStringLiteral("viewFilterAction"));
        action->addItem(tr("Hide"), QStringLiteral("hide"));
        action->addItem(tr("Halftone"), QStringLiteral("halftone"));
        action->addItem(tr("Line override"), QStringLiteral("line"));
        auto* lineColour = new QLineEdit(QStringLiteral("#808080"), &editor);
        auto* lineWeight = new QDoubleSpinBox(&editor);
        lineWeight->setRange(0.01, 5.0);
        lineWeight->setDecimals(2);
        lineWeight->setValue(0.18);
        form->addRow(tr("Filter name:"), name);
        form->addRow(tr("Property:"), property);
        form->addRow(tr("Operator:"), op);
        form->addRow(tr("Value:"), value);
        form->addRow(tr("Then:"), action);
        form->addRow(tr("Line colour:"), lineColour);
        form->addRow(tr("Line weight:"), lineWeight);
        auto syncAction = [action, lineColour, lineWeight] {
            const bool line = action->currentData().toString() == QLatin1String("line");
            lineColour->setEnabled(line);
            lineWeight->setEnabled(line);
        };
        connect(action, &QComboBox::currentIndexChanged, &editor, [syncAction](int) { syncAction(); });
        syncAction();
        auto* ok = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &editor);
        form->addRow(ok);
        connect(ok, &QDialogButtonBox::accepted, &editor, &QDialog::accept);
        connect(ok, &QDialogButtonBox::rejected, &editor, &QDialog::reject);
        if (editor.exec() != QDialog::Accepted)
            return;
        const QString filterName = name->text().trimmed();
        const QString prop = property->text().trimmed();
        if (filterName.isEmpty() || prop.isEmpty())
            return;
        const QString id = filterName.toLower().replace(
            QRegularExpression(QStringLiteral("[^a-z0-9]+")), QStringLiteral("-"));
        QJsonObject when{{"property", prop}, {"op", op->currentData().toString()}};
        if (!value->text().trimmed().isEmpty())
            when.insert(QStringLiteral("value"), value->text().trimmed());
        QJsonObject then;
        const QString how = action->currentData().toString();
        if (how == QLatin1String("halftone"))
            then.insert(QStringLiteral("halftone"), true);
        else if (how == QLatin1String("line")) {
            then.insert(QStringLiteral("line_color"), lineColour->text().trimmed());
            then.insert(QStringLiteral("line_weight"), lineWeight->value());
        } else
            then.insert(QStringLiteral("hide"), true);
        const QJsonArray rules{QJsonObject{{"name", filterName}, {"when", when}, {"then", then}}};
        const QJsonObject r = bridge("save_view_filter",
            {id, filterName, QString::fromUtf8(QJsonDocument(rules).toJson(QJsonDocument::Compact))});
        if (!r.value("ok").toBool()) {
            showError(tr("View filters"), r.value("error").toString());
            return;
        }
        m_settings = r.value("settings").toObject();
        setWindowModified(isDirty());
        refresh();
    });
    connect(remove, &QPushButton::clicked, &dialog, [this, list, refresh] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("delete_view_filter", {item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("View filters"), r.value("error").toString());
            return;
        }
        m_settings = r.value("settings").toObject();
        setWindowModified(isDirty());
        refresh();
    });
    dialog.exec();
}

void MainWindow::clearDrawingCrop()
{
    const QString key = currentViewKey();
    if (!m_drawingViews.contains(key)) {
        m_status->showMessage(tr("Open a drawing first: its crop is what this clears"));
        return;
    }
    const QJsonObject r = bridge("set_drawing_crop", {key, QStringLiteral("0"), QStringLiteral("0"),
                                                       QStringLiteral("0"), QStringLiteral("0")});
    if (!r.value("ok").toBool()) {
        showError(tr("Clear drawing crop"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    regenerateDrawing(key);
    m_status->showMessage(tr("Drawing crop cleared"));
}

void MainWindow::viewRangeDialog()
{
    if (!m_viewport)
        return;
    CutSettings& settings = m_cuts[m_viewport];
    QDialog dialog(this);
    dialog.setWindowTitle(tr("View range"));
    auto* form = new QFormLayout(&dialog);
    auto* top = new LengthSpinBox(&dialog);
    top->setRange(0.0, 100.0);
    top->setValue(settings.height);
    auto* limited = new QCheckBox(tr("Show down to a limit below the level"), &dialog);
    limited->setChecked(settings.viewDepth >= 0.0);
    auto* bottom = new LengthSpinBox(&dialog);
    bottom->setRange(0.0, 50.0);
    bottom->setValue(settings.viewDepth >= 0.0 ? settings.viewDepth : 1.0);
    bottom->setEnabled(limited->isChecked());
    connect(limited, &QCheckBox::toggled, bottom, &QDoubleSpinBox::setEnabled);
    form->addRow(tr("Cut height above the level:"), top);
    form->addRow(QString(), limited);
    form->addRow(tr("Depth below the level:"), bottom);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    {
        const QSignalBlocker blockCut(m_planCut), blockHeight(m_cutHeight);
        m_planCut->setChecked(true); // a top means a horizontal cut
        m_cutHeight->setValue(top->value());
    }
    settings.planCut = true;
    settings.height = top->value();
    settings.viewDepth = limited->isChecked() ? bottom->value() : -1.0;
    applyCutsTo(m_viewport, settings);
    m_status->showMessage(tr("View range set"));
}

void MainWindow::clearViewRange()
{
    auto it = m_cuts.find(m_viewport);
    if (it == m_cuts.end() || it->viewDepth < 0.0)
        return;
    it->viewDepth = -1.0;
    applyCutsTo(m_viewport, *it);
    m_status->showMessage(tr("View range cleared"));
}

void MainWindow::updateCutSliderRange()
{
    // From the level up to the next level (or 4 m), in centimetres.
    const QSignalBlocker block(m_cutSlider);
    m_cutSlider->setRange(0, int(std::lround(std::max(heightToNextLevel(), 1.0) * 100)));
    m_cutSlider->setValue(int(std::lround(m_cutHeight->value() * 100)));
}

void MainWindow::applyCuts()
{
    CutSettings& mine = m_cuts[m_viewport]; // the active view's cuts follow the controls
    mine.planCut = m_planCut->isChecked();
    mine.box = false; // D217: the box is six cut planes, not a bounds box
    mine.bounds = Bnd_Box();
    mine.height = m_cutHeight->value();
    applyCutsTo(m_viewport, mine);
}

void MainWindow::applyCutsTo(Viewport* view, CutSettings& settings)
{
    CutState state;
    state.planCut = settings.planCut;
    // The cut height is measured from the active level (like a plan's view range).
    state.height = (m_levels ? m_levels->activeElevation() : 0.0) + settings.height;
    state.box = settings.box;
    state.bounds = settings.bounds;
    state.crop = settings.crop;
    state.hasBottom = settings.viewDepth >= 0.0;
    state.bottom = (m_levels ? m_levels->activeElevation() : 0.0) - std::max(settings.viewDepth, 0.0);
    state.planes.assign(settings.planes.begin(), settings.planes.end());
    int limit = view->clipPlaneLimit();
    if (limit <= 0)
        limit = 32; // headless views cannot ask: assume room for the documented minimum

    view->clearClipPlanes();
    view->addClipPlanes(makePlanes(state, limit));

    // Poché: the plan cut and each user plane that actually got a clip plane. Every section is
    // clipped against the other cut half-spaces, so intersecting cuts meet cleanly.
    std::vector<gp_Pln> keep, sections;
    if (state.planCut) {
        const gp_Pln plan(gp_Pnt(0, 0, state.height), gp_Dir(0, 0, -1)); // keep below
        keep.push_back(plan);
        sections.push_back(plan);
    }
    if (state.box && !state.bounds.IsVoid()) {
        double x0, y0, z0, x1, y1, z1;
        state.bounds.Get(x0, y0, z0, x1, y1, z1);
        keep.emplace_back(gp_Pnt(x0, 0, 0), gp_Dir(1, 0, 0));
        keep.emplace_back(gp_Pnt(x1, 0, 0), gp_Dir(-1, 0, 0));
        keep.emplace_back(gp_Pnt(0, y0, 0), gp_Dir(0, 1, 0));
        keep.emplace_back(gp_Pnt(0, y1, 0), gp_Dir(0, -1, 0));
        keep.emplace_back(gp_Pnt(0, 0, z0), gp_Dir(0, 0, 1));
        keep.emplace_back(gp_Pnt(0, 0, z1), gp_Dir(0, 0, -1));
    }
    if (!state.crop.IsVoid()) {
        double x0, y0, _z0, x1, y1, _z1;
        state.crop.Get(x0, y0, _z0, x1, y1, _z1);
        keep.emplace_back(gp_Pnt(x0, 0, 0), gp_Dir(1, 0, 0));
        keep.emplace_back(gp_Pnt(x1, 0, 0), gp_Dir(-1, 0, 0));
        keep.emplace_back(gp_Pnt(0, y0, 0), gp_Dir(0, 1, 0));
        keep.emplace_back(gp_Pnt(0, y1, 0), gp_Dir(0, -1, 0));
    }
    if (state.hasBottom)
        keep.emplace_back(gp_Pnt(0, 0, state.bottom), gp_Dir(0, 0, 1));
    const int room = maxUserPlanes(limit, state.planCut, state.box && !state.bounds.IsVoid(),
                                   !state.crop.IsVoid(), state.hasBottom);
    int used = 0;
    bool selectedClipped = false;
    for (int i = 0; i < settings.planes.size(); ++i) {
        const CutPlane& p = settings.planes[i];
        if (!p.enabled)
            continue;
        if (used >= room)
            break; // beyond the driver's limit: no clip plane, so no section either
        ++used;
        keep.push_back(p.plane());
        if (i == settings.selectedPlane)
            selectedClipped = true;
    }
    // The cut face belongs to the selected plane only: other enabled planes cut, but draw no poché
    // (a row of intersecting cuts used to fill the view with hatch). Visible hides the face and handle
    // without turning the cut off.
    const bool hasSelection = settings.selectedPlane >= 0 && settings.selectedPlane < settings.planes.size();
    if (selectedClipped && settings.planes[settings.selectedPlane].visible)
        sections.push_back(settings.planes[settings.selectedPlane].plane());
    view->setSectionPlanes(keep, sections);
    if (view->pocheSkipped())
        m_status->showMessage(tr("Plan cut: poché omitted above 20,000 visible elements"));

    // The selected plane's rectangle and normal handle belong to the 3D view only; Visible keeps the
    // plane drawable while it is disabled, so it can be found and turned back on.
    if (view == modelView() && hasSelection && settings.planes[settings.selectedPlane].visible) {
        const Bnd_Box box = view->boundsOf({});
        double half = 1.5;
        if (!box.IsVoid()) {
            double x0, y0, z0, x1, y1, z1;
            box.Get(x0, y0, z0, x1, y1, z1);
            half = std::max(0.75, 0.45 * gp_Pnt(x0, y0, z0).Distance(gp_Pnt(x1, y1, z1)));
        }
        view->setCutPlaneOverlay(settings.planes[settings.selectedPlane].plane(), half);
    } else {
        view->clearCutPlaneOverlay();
    }
}

void MainWindow::showAbout()
{
    QMessageBox::about(this, tr("About NicBim"),
        tr("NicBim %1\nOpen-source native BIM for architects, with version control built in.\n"
           "License: GPL-3.0-or-later")
            .arg(QStringLiteral(KIMBIM_VERSION)));
}

void MainWindow::showError(const QString& title, const QString& message)
{
    m_status->showMessage(message);
    if (!m_quiet)
        QMessageBox::critical(this, title, message);
}

void MainWindow::openDialog()
{
    const QString path = QFileDialog::getOpenFileName(this, tr("Open"), QString(),
        tr("NicBim and IFC files (*.nic *.ifc);;NicBim projects (*.nic);;IFC files (*.ifc)"));
    if (!path.isEmpty())
        openPath(path);
}

void MainWindow::openFile(const QString& path)
{
    stopLoading();
    closeLoadProgress();
    ++m_openToken; // a previous model's background panels must not land here
    m_openPending = 0;
    ++m_snapToken; // and its snap data
    m_snapWanted = m_snapToken;
    closePlanTabs(); // the old model's levels
    m_viewport->clear();
    m_tree->clear();
    m_properties->clear();
    m_selection.clear();
    m_seenStepId = 0; // the new model's history starts again
    if (m_undoPanel)
        m_undoPanel->setHistory({}, {});
    m_path = path;
    m_loading = true;
    m_loadedElements = 0;
    m_loadTimer.start();
    m_status->showMessage(tr("Opening %1...").arg(QFileInfo(path).fileName()));
    showLoadProgress(tr("Opening %1...").arg(QFileInfo(path).fileName()));
    m_loader->reset();
    QMetaObject::invokeMethod(m_loader, "load", Qt::QueuedConnection, Q_ARG(QString, path));
}

void MainWindow::stopLoading()
{
    if (!m_loading)
        return;
    closeLoadProgress();
    m_loader->requestStop();
    // The loader stops after its current chunk; drain its queued signals so they don't hit a new model.
    while (m_loading)
        QApplication::processEvents(QEventLoop::AllEvents, 50);
}

void MainWindow::showLoadProgress(const QString& text)
{
    if (m_quiet)
        return; // tests and the self-test drive the window directly, with no dialogs
    if (!m_loadProgress) {
        m_loadProgress = new QProgressDialog(this);
        m_loadProgress->setWindowTitle(tr("Opening model"));
        m_loadProgress->setWindowModality(Qt::ApplicationModal);
        m_loadProgress->setCancelButton(nullptr); // a half-loaded model is not a state to go back to
        m_loadProgress->setAutoClose(false);
        m_loadProgress->setAutoReset(false);
        m_loadProgress->setMinimumDuration(0); // a medium model takes a while: no 300 ms grace
        m_loadProgress->setMinimumWidth(420);
        m_loadProgress->setRange(0, 0); // busy: the geometry count is the label
    }
    m_loadProgress->setLabelText(text);
    m_loadProgress->show();
    m_loadProgress->raise();
}

void MainWindow::updateLoadProgress(const QString& text)
{
    if (!m_loadProgress)
        return;
    m_loadProgress->setLabelText(text);
    m_loadProgress->raise();
}

void MainWindow::closeLoadProgress()
{
    if (!m_loadProgress)
        return;
    m_loadProgress->hide();
    m_loadProgress->reset();
}

void MainWindow::closeEvent(QCloseEvent* event)
{
    if (!maybeSave()) {
        event->ignore();
        return;
    }
    stopAgentLive();
    stopLoading();
    closeLoadProgress(); // a dialog left by a load that never finished
    bridge("close_document"); // the lock and the working folder go
    if (!m_quiet) {
        m_prefs.setLayout(m_dock->saveLayout()); // D71: the next session's layout (D72: in preferences)
        m_prefs.setWindowGeometry(saveGeometry());
        m_prefs.save();
    }
    event->accept();
}

QJsonObject MainWindow::bridge(const char* fn, const QStringList& args)
{
    QString error;
    QJsonObject r = PythonEngine::instance().callJson(fn, args, &error).object();
    if (r.isEmpty() && !error.isEmpty())
        r = QJsonObject{{"ok", false}, {"error", error}};
    return r;
}

QJsonObject MainWindow::bridgeInBackground(const char* fn, const QStringList& args, const QString& label)
{
    // A worker thread runs the call; a window-modal progress dialog keeps the window repainting while
    // blocking input, so nothing else reaches the bridge meanwhile (the recovery timer waits too).
    m_recoveryTimer.stop();
    QJsonObject r;
    QString error;
    const QByteArray name(fn);
    QThread* worker = QThread::create([&] { r = PythonEngine::instance().callJson(name.constData(), args, &error).object(); });
    QProgressDialog progress(label, QString(), 0, 0, this);
    progress.setWindowTitle(QStringLiteral("NicBim"));
    progress.setWindowModality(Qt::ApplicationModal);
    progress.setCancelButton(nullptr); // the Python call can't be interrupted
    progress.setMinimumDuration(m_quiet ? std::numeric_limits<int>::max() : 300);
    QEventLoop loop;
    connect(worker, &QThread::finished, &loop, &QEventLoop::quit);
    QApplication::setOverrideCursor(Qt::WaitCursor);
    worker->start();
    loop.exec(QEventLoop::ExcludeUserInputEvents);
    worker->wait();
    delete worker;
    QApplication::restoreOverrideCursor();
    restartRecoveryTimer();
    if (r.isEmpty() && !error.isEmpty())
        r = QJsonObject{{"ok", false}, {"error", error}};
    return r;
}

void MainWindow::runBridgeAsync(std::function<QJsonObject()> job, std::function<void(const QJsonObject&)> apply,
    std::function<void()> done)
{
    // The Python call runs off the GUI thread; `apply` and `done` run on the GUI thread. Callers
    // pass a token in their lambda and ignore a result that belongs to a model they left behind.
    QPointer<MainWindow> self(this);
    QThread* worker = QThread::create([self, job = std::move(job), apply = std::move(apply), done = std::move(done)] {
        QJsonObject result;
        try {
            result = job();
        } catch (...) {
            result = QJsonObject{{"ok", false}};
        }
        if (!self)
            return;
        // The receiver is the window: Qt drops the queued call if it is already destroyed.
        QMetaObject::invokeMethod(self.data(), [apply, done, result] {
            if (apply)
                apply(result);
            if (done)
                done();
        }, Qt::QueuedConnection);
    });
    connect(worker, &QThread::finished, worker, &QObject::deleteLater);
    worker->start();
}

namespace {

// A bridge call with no MainWindow dependency, for background jobs (the window may be gone).
QJsonObject bridgeCall(const char* fn, const QStringList& args = {})
{
    QString error;
    QJsonObject r = PythonEngine::instance().callJson(fn, args, &error).object();
    if (r.isEmpty() && !error.isEmpty())
        r = QJsonObject{{"ok", false}, {"error", error}};
    return r;
}

QString jsonList(const QStringList& list)
{
    return QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(list)).toJson(QJsonDocument::Compact));
}

// One JSON value as text: serialize a one-element array and strip the brackets.
QString jsonValue(const QJsonValue& v)
{
    return QString::fromUtf8(QJsonDocument(QJsonArray{v}).toJson(QJsonDocument::Compact)).mid(1).chopped(1);
}

} // namespace

void MainWindow::setSelection(const QStringList& guids)
{
    QStringList expanded = guids;
    expandAssemblies(expanded); // D88: a flight, landing or plan symbol selects its stair
    for (const QString& g : QStringList(expanded))
        if (const auto it = m_instanceOf.constFind(g); it != m_instanceOf.constEnd())
            for (const QString& m : m_instanceMembers.value(*it))
                if (!expanded.contains(m))
                    expanded << m;
    if (expanded.size() != guids.size()) { // a click on an instance takes the whole instance
        QStringList shown = expanded;
        for (const QString& g : expanded)
            if (m_assemblyType.contains(g))
                shown << g + QStringLiteral("~symbol") << g + QStringLiteral("~above");
        m_viewport->selectGuids(shown);
        m_tree->selectGuids(expanded);
    }
    expanded.removeIf([](const QString& g) { return g.contains(QLatin1Char('~')); });
    m_selection = expanded;
    // The bottom bar's summary: "1 Wall", "2 Walls", or "5 element(s)" for several kinds.
    QSet<QString> kinds;
    QStringList counted; // a stair counts once, not with its flights and landings (D88)
    for (const QString& g : expanded) {
        if (m_assemblyOf.contains(g))
            continue;
        counted << g;
        const QString type = m_assemblyType.value(g, m_viewport->typeOf(g));
        kinds.insert(type.isEmpty() ? QStringLiteral("IfcAnnotation") : type); // D393: no plan or 3D view has it
    }
    if (counted.isEmpty())
        m_status->setSelection(QString());
    else if (kinds.size() == 1)
        m_status->setSelection(QStringLiteral("%1 %2").arg(counted.size()).arg(counted.size() == 1
            ? ModelTreePanel::plainName(*kinds.constBegin()) : ModelTreePanel::plainPlural(*kinds.constBegin())));
    else
        m_status->setSelection(tr("%n element(s)", nullptr, int(counted.size())));
    refreshProperties();
    if (!guids.isEmpty())
        m_status->showMessage(tr("%n element(s) selected", nullptr, int(guids.size())));
}

void MainWindow::refreshProperties()
{
    if (m_selection.isEmpty()) {
        m_properties->clear();
        return;
    }
    m_properties->showMulti(bridge("properties_multi", {jsonList(m_selection)}));
}

bool MainWindow::applyPropertyEdit(const QString& pset, const QString& prop, const QJsonValue& value)
{
    if (m_selection.isEmpty())
        return false;
    // The Dimensions group is live geometry, not a property set: it edits the elements' shape.
    if (pset == QLatin1String("KIMBIM_Annotation") && (prop == QLatin1String("Text") || prop == QLatin1String("Size"))) {
        bool all = true;
        for (const QString& g : std::as_const(m_selection)) {
            const QString v = value.isDouble() ? QString::number(value.toDouble(), 'g', 17) : value.toString();
            const QJsonObject r = bridge(prop == QLatin1String("Size") ? "set_annotation_size" : "set_annotation_text", {g, v});
            if (!r.value("ok").toBool())
                m_status->showMessage(tr("Could not change %1").arg(prop) + QStringLiteral(": ") + r.value("error").toString());
            all = all && r.value("ok").toBool();
            afterEdit(r);
        }
        return all;
    }
    // D110: a section/elevation's own view: the friendly Section group and the raw drawing properties
    // edit through the drawing's operations, so its placement and its generated drawing follow.
    const bool drawingView = pset == QLatin1String("Section")
        || (pset == QLatin1String("KIMBIM_Drawing")
            && (prop == QLatin1String("Tilt") || prop == QLatin1String("Base") || prop == QLatin1String("Depth")));
    if (drawingView) {
        const QString fn = prop.startsWith(QLatin1String("Tilt")) ? QStringLiteral("set_drawing_tilt")
            : prop.startsWith(QLatin1String("Base"))                  ? QStringLiteral("set_drawing_base")
                                                                      : QStringLiteral("set_drawing_depth");
        bool all = true;
        for (const QString& g : std::as_const(m_selection)) {
            const QString v = value.isDouble() ? QString::number(value.toDouble(), 'g', 17) : value.toString();
            const QJsonObject r = bridge(fn.toUtf8().constData(), {g, v});
            if (!r.value("ok").toBool())
                m_status->showMessage(tr("Could not change %1").arg(prop) + QStringLiteral(": ") + r.value("error").toString());
            all = all && r.value("ok").toBool();
            afterEdit(r);
        }
        return all;
    }
    // D97: wall geometry (reference line, slant) and surface overrides.
    if (pset == QLatin1String("Geometry") || pset == QLatin1String("Surfaces")) {
        const QJsonObject r = bridge("set_element_setting", {jsonList(m_selection), pset, prop,
            value.isDouble() ? QString::number(value.toDouble(), 'g', 17) : value.toString()});
        if (!r.value("ok").toBool())
            showError(tr("Could not change %1").arg(prop), r.value("error").toString());
        afterEdit(r);
        return r.value("ok").toBool();
    }
    const QJsonObject r = pset == QLatin1String("Dimensions")
        ? bridge("set_dimension", {jsonList(m_selection), prop,
              value.isDouble() ? QString::number(value.toDouble(), 'g', 17) : value.toString()})
        : bridge("set_property", {jsonList(m_selection), pset, prop, jsonValue(value)});
    if (!r.value("ok").toBool())
        showError(tr("Could not change %1").arg(prop), r.value("error").toString());
    afterEdit(r);
    return r.value("ok").toBool();
}

bool MainWindow::applyName(const QString& name)
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("set_name", {jsonList(m_selection), name});
    afterEdit();
    return r.value("ok").toBool();
}

bool MainWindow::removeProperty(const QString& pset, const QString& prop)
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("remove_property", {jsonList(m_selection), pset, prop});
    afterEdit();
    return r.value("ok").toBool();
}

bool MainWindow::applyTypeEdit(const QString& pset, const QString& prop, const QJsonValue& value)
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("set_type_property", {jsonList(m_selection), pset, prop, jsonValue(value)});
    if (!r.value("ok").toBool())
        showError(tr("Could not change %1").arg(prop), r.value("error").toString());
    else
        m_status->showMessage(tr("%1 changed on the type: %n element(s) updated", nullptr, r.value("elements").toInt()).arg(prop));
    afterEdit();
    return r.value("ok").toBool();
}

bool MainWindow::resetToType(const QString& pset, const QString& prop)
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("reset_to_type", {jsonList(m_selection), pset, prop});
    afterEdit();
    return r.value("ok").toBool();
}

void MainWindow::typeEditDialog(const QString& pset, const QString& prop)
{
    const QJsonObject usage = bridge("type_usage", {jsonList(m_selection), pset, prop});
    QStringList typeNames;
    for (const auto& t : usage.value("types").toArray())
        typeNames << t.toObject().value("name").toString();
    if (typeNames.isEmpty())
        return;
    QTreeWidgetItem* item = m_properties->itemFor(pset, prop);
    const QString current = item && item->text(1) != m_properties->variesText() ? item->text(1) : QString();
    bool ok = false;
    const QString value = QInputDialog::getText(this, tr("Edit type value"),
        tr("%1 on type %2:").arg(prop, typeNames.join(QStringLiteral(", "))), QLineEdit::Normal, current, &ok);
    if (!ok)
        return;
    QString message = tr("This changes %1 for %n element(s) of this type, including elements that are not selected.",
        nullptr, usage.value("elements").toInt()).arg(prop);
    if (const int untyped = usage.value("untyped").toInt())
        message += QStringLiteral("\n") + tr("%n selected element(s) have no type and will not change.", nullptr, untyped);
    if (!m_quiet
        && QMessageBox::question(this, tr("Edit type value"), message, QMessageBox::Ok | QMessageBox::Cancel)
            != QMessageBox::Ok)
        return;
    applyTypeEdit(pset, prop, QJsonValue(value));
}

bool MainWindow::newFromTemplate(const QString& path)
{
    if (!prepareToOpen())
        return false;
    const QJsonObject r = bridge("new_from_template", {path, m_prefs.newProjectSchema()});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not create the project"), r.value("error").toString());
        return false;
    }
    if (!r.value("path").toString().isEmpty()) { // an office template: load it like a file
        endCompare();
        openFile(r.value("path").toString());
        return true;
    }
    resetForNewModel(); // the old newProject() body after its bridge call
    return true;
}

bool MainWindow::newProject()
{
    return newFromTemplate(QStringLiteral("builtin"));
}

void MainWindow::resetForNewModel()
{
    stopAgentLive();
    closePlanTabs(); // the old model's levels
    m_viewport->clear();
    m_properties->clear();
    m_selection.clear();
    m_path.clear();
    m_tree->setTree(bridge("spatial_tree"));
    refreshLevels();
    m_types->clear();
    m_warnedInconsistent = false;
    afterEdit();
    refreshProject();
    loadProjectSettings();
    m_currentView.clear();
    refreshLayers();
    refreshAnnotations();
    refreshDrawings();
    refreshSheets();
    m_status->showMessage(tr("New project"));
}

void MainWindow::refreshLevels()
{
    const int before = m_levels->count();
    const QJsonArray storeys = bridge("storeys").value("storeys").toArray();
    QStringList keep; // plan tabs of levels that still exist (deleted or undone levels: their tabs go)
    for (const auto& s : storeys)
        keep << QStringLiteral("plan:") + s.toObject().value("guid").toString();
    closePlanTabs(keep);
    m_levels->setStoreys(storeys);
    if (before != m_levels->count() && before > 0)
        m_tree->refreshTree(bridge("spatial_tree")); // a level was added or undone
}

bool MainWindow::addLevel(const QString& name, double elevation, bool fitBetween)
{
    // D92: insert level, push above (Archicad, default) or fit between the levels around it (Revit).
    const QJsonObject r = fitBetween
        ? bridge("insert_storey", {name, QString::number(elevation, 'g', 17), QStringLiteral("1")})
        : bridge("add_storey", {name, QString::number(elevation, 'g', 17)});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not add the level"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_levels->setActive(r.value("guid").toString());
    return true;
}

void MainWindow::addLevelDialog()
{
    double highest = 0.0;
    bool any = false;
    for (const auto& s : bridge("storeys").value("storeys").toArray()) {
        highest = any ? std::max(highest, s.toObject().value("elevation").toDouble()) : s.toObject().value("elevation").toDouble();
        any = true;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Add level"));
    auto* form = new QFormLayout(&dialog);
    auto* nameEdit = new QLineEdit(tr("Level %1").arg(m_levels->count() + 1), &dialog);
    nameEdit->setObjectName(QStringLiteral("levelName"));
    form->addRow(tr("Name:"), nameEdit);
    auto* elev = new LengthSpinBox(&dialog);
    elev->setObjectName(QStringLiteral("levelElevation"));
    elev->setRange(-1000.0, 10000.0);
    elev->setValue(any ? highest + 3.0 : 0.0);
    form->addRow(tr("Elevation:"), elev);
    // D92: push above (default, Archicad) or fit in the middle of the gap (Revit).
    auto* fit = new QCheckBox(tr("Fit between the levels around this elevation (Revit)"), &dialog);
    fit->setObjectName(QStringLiteral("levelFitBetween"));
    form->addRow(QString(), fit);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    lockProtected(dialog, QStringLiteral("levels"));
    if (dialog.exec() != QDialog::Accepted || nameEdit->text().trimmed().isEmpty())
        return;
    addLevel(nameEdit->text().trimmed(), elev->value(), fit->isChecked());
}

void MainWindow::levelsDialog()
{
    // D79 (Archicad's Story Settings): edited in the dialog, applied on OK as one undo step.
    const QJsonObject table = bridge("levels_table");
    const QString unit = m_settings.value("length_unit").toString(QStringLiteral("m"));
    const double factor = unitFactor(unit);
    LevelsDialog dialog(table.value("levels").toArray(), unit, factor, m_settings.value("length_decimals").toInt(2), this);
    lockProtected(dialog, QStringLiteral("levels"));
    if (dialog.exec() != QDialog::Accepted || !dialog.table().modified())
        return;
    const QJsonObject r = bridge("edit_storeys",
        {QString::fromUtf8(QJsonDocument(dialog.table().changes()).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not change the levels"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Levels changed"));
}

void MainWindow::materialsDialog(MaterialsEdits::Kind kind)
{
    // D96: edited in the dialog, applied on OK as one undo step (like the Levels dialog).
    const QJsonObject state = bridge("materials_state");
    if (!state.value("ok").toBool()) {
        showError(tr("Materials"), state.value("error").toString());
        return;
    }
    MaterialsDialog dialog(state, m_viewport->graphics().pens(), this);
    dialog.showTab(kind);
    lockProtected(dialog, QStringLiteral("types"));
    if (dialog.exec() != QDialog::Accepted || !dialog.edits().modified())
        return;
    const QJsonObject r = bridge("apply_materials",
        {QString::fromUtf8(QJsonDocument(dialog.edits().changes()).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not change the materials"), r.value("error").toString());
        return;
    }
    afterEdit(r); // also restyles: cut fills come from the materials
    m_status->showMessage(tr("Materials changed"));
}

bool MainWindow::setElementMaterial(const QString& kind, const QString& name)
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("assign_material", {jsonList(m_selection), kind, name});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        refreshProperties();
        return false;
    }
    afterEdit(r); // also restyles: the cut fill follows the material
    m_status->showMessage(tr("%n element(s) changed", nullptr, r.value("changed").toInt()));
    return true;
}

void MainWindow::materialsCommand(const char* command, const QString& done)
{
    const QJsonObject r = bridge(command);
    if (!r.value("ok").toBool()) {
        showError(tr("Materials"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(done);
}

void MainWindow::refreshConstructionGrid()
{
    // D98: the project's grid (spacing, subdivisions, angle, origin) with the user's show/snap toggles.
    if (!m_wallTool)
        return; // the tools are not built yet
    const QJsonObject g = m_settings.value("construction_grid").toObject();
    const double spacing = g.value("spacing").toDouble(1.0);
    const int subdivisions = std::max(1, g.value("subdivisions").toInt(4));
    const double angle = g.value("angle").toDouble(0.0) * M_PI / 180.0;
    const QJsonArray o = g.value("origin").toArray();
    const QPointF origin(o.size() == 2 ? o[0].toDouble() : 0.0, o.size() == 2 ? o[1].toDouble() : 0.0);
    const bool snap = m_gridSnap && m_gridSnap->isChecked();
    for (Snapper* s : {&m_wallTool->snapper(), &m_polygonTool->snapper(), &m_twoPointTool->snapper(),
             &m_rotateTool->snapper(), &m_gripTool->snapper(), &m_measure->tool()->snapper(), &m_modifyTool->snapper(),
             &m_draftTool->snapper()})
    {
        s->setSnapGrid(origin, angle, snap ? spacing / subdivisions : 0.0);
        s->setSpecialPoints(m_prefs.value(QStringLiteral("snap_divisions")).toInt(0),
            m_prefs.value(QStringLiteral("snap_distance")).toDouble(0.0)); // D98
    }
    Viewport::ConstructionGrid grid;
    grid.show = m_gridShow && m_gridShow->isChecked();
    grid.spacing = spacing;
    grid.subdivisions = subdivisions;
    grid.angle = angle;
    grid.origin = origin;
    // just over the level's floor: behind furniture, stairs and walls, like Archicad's background grid
    grid.z = (m_levels ? m_levels->activeElevation() : 0.0) + 0.003;
    if (m_viewport)
        m_viewport->setConstructionGrid(grid);
}

void MainWindow::setSpecialSnapPoints(int divisions, double distance)
{
    m_prefs.setValue(QStringLiteral("snap_divisions"), divisions > 2 ? divisions : 0);
    m_prefs.setValue(QStringLiteral("snap_distance"), std::max(0.0, distance));
    m_prefs.save();
    refreshConstructionGrid();
    m_status->showMessage(divisions > 2 || distance > 0
            ? tr("Special snap points: %1 divisions, %2 m from the ends").arg(divisions > 2 ? divisions : 2).arg(distance)
            : tr("Special snap points off"));
}

void MainWindow::gridOptionsDialog()
{
    const QJsonObject g = m_settings.value("construction_grid").toObject();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Grid options"));
    dialog.setObjectName(QStringLiteral("gridOptionsDialog"));
    auto* form = new QFormLayout(&dialog);
    auto number = [&](const char* name, double value, double lo, double hi, int decimals, const QString& suffix) {
        auto* s = new QDoubleSpinBox(&dialog);
        s->setObjectName(QLatin1String(name));
        s->setRange(lo, hi);
        s->setDecimals(decimals);
        s->setSuffix(suffix);
        s->setValue(value);
        return s;
    };
    const QJsonArray o = g.value("origin").toArray();
    auto* spacing = number("gridSpacing", g.value("spacing").toDouble(1.0), 0.01, 1000.0, 3, QStringLiteral(" m"));
    auto* subdivisions = new QSpinBox(&dialog);
    subdivisions->setObjectName(QStringLiteral("gridSubdivisions"));
    subdivisions->setRange(1, 100);
    subdivisions->setValue(g.value("subdivisions").toInt(4));
    auto* angle = number("gridAngle", g.value("angle").toDouble(0.0), -360.0, 360.0, 2, QStringLiteral("\u00b0"));
    auto* ox = number("gridOriginX", o.size() == 2 ? o[0].toDouble() : 0.0, -1e6, 1e6, 3, QStringLiteral(" m"));
    auto* oy = number("gridOriginY", o.size() == 2 ? o[1].toDouble() : 0.0, -1e6, 1e6, 3, QStringLiteral(" m"));
    form->addRow(tr("Main line spacing:"), spacing);
    form->addRow(tr("Subdivisions:"), subdivisions);
    form->addRow(tr("Angle:"), angle);
    form->addRow(tr("Origin x:"), ox);
    form->addRow(tr("Origin y:"), oy);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    if (dialog.exec() != QDialog::Accepted)
        return;
    setConstructionGrid(spacing->value(), subdivisions->value(), angle->value(), QPointF(ox->value(), oy->value()));
}

void MainWindow::gridSystemDialog()
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Grid system"));
    dialog.setObjectName(QStringLiteral("gridSystemDialog"));
    auto* form = new QFormLayout(&dialog);
    auto number = [&](const char* name, double value, double lo, double hi, const QString& suffix) {
        auto* s = new QDoubleSpinBox(&dialog);
        s->setObjectName(QLatin1String(name));
        s->setRange(lo, hi);
        s->setDecimals(3);
        s->setSuffix(suffix);
        s->setValue(value);
        return s;
    };
    auto* across = new QLineEdit(QStringLiteral("6 6 6"), &dialog);
    across->setObjectName(QStringLiteral("gridAcross"));
    across->setToolTip(tr("Distances between the numbered lines, in metres (e.g. 6 6 4.5)"));
    auto* along = new QLineEdit(QStringLiteral("5 5"), &dialog);
    along->setObjectName(QStringLiteral("gridAlong"));
    along->setToolTip(tr("Distances between the lettered lines, in metres"));
    auto* x = number("gridSystemX", 0.0, -1e6, 1e6, QStringLiteral(" m"));
    auto* y = number("gridSystemY", 0.0, -1e6, 1e6, QStringLiteral(" m"));
    auto* angle = number("gridSystemAngle", 0.0, -360.0, 360.0, QString::fromUtf8("°"));
    auto* extension = number("gridSystemExtension", 1.5, 0.0, 100.0, QStringLiteral(" m"));
    form->addRow(tr("Numbered lines (1, 2, 3...) spacings:"), across);
    form->addRow(tr("Lettered lines (A, B, C...) spacings:"), along);
    form->addRow(tr("First crossing x:"), x);
    form->addRow(tr("First crossing y:"), y);
    form->addRow(tr("Angle:"), angle);
    form->addRow(tr("Lines reach past the last crossing by:"), extension);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    if (dialog.exec() != QDialog::Accepted)
        return;
    auto spacings = [](const QString& text) {
        QJsonArray out;
        for (const QString& part : text.split(QRegularExpression(QStringLiteral("[\\s;]+")), Qt::SkipEmptyParts)) {
            bool ok = false;
            const double v = QLocale().toDouble(part, &ok);
            out.append(ok ? v : QLocale::c().toDouble(part));
        }
        return out;
    };
    addGridSystem(QPointF(x->value(), y->value()), angle->value(), spacings(across->text()), spacings(along->text()),
        extension->value());
}

bool MainWindow::addGridSystem(QPointF corner, double angleDegrees, const QJsonArray& across, const QJsonArray& along,
    double extension)
{
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    auto compact = [](const QJsonArray& a) { return QString::fromUtf8(QJsonDocument(a).toJson(QJsonDocument::Compact)); };
    const QJsonObject r = bridge("add_grid_system", {m_levels->activeStorey(), num(corner.x()), num(corner.y()),
        num(angleDegrees), compact(across), compact(along), num(extension)});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not add the grid system"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n grid line(s) added", nullptr, r.value("changed").toInt()));
    return true;
}

bool MainWindow::setConstructionGrid(double spacing, int subdivisions, double angleDegrees, QPointF origin)
{
    const QJsonObject grid{{"spacing", spacing}, {"subdivisions", subdivisions}, {"angle", angleDegrees},
        {"origin", QJsonArray{origin.x(), origin.y()}}};
    const QJsonObject r = bridge("set_project_settings", {QString::fromUtf8(QJsonDocument(QJsonObject{
        {"construction_grid", grid}}).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Grid options"), r.value("error").toString());
        return false;
    }
    m_settings = bridge("project_settings").value("settings").toObject();
    setWindowModified(isDirty());
    refreshConstructionGrid();
    return true;
}

void MainWindow::setPlanView(bool plan)
{
    // D71: a plan is its level's tab; 3 goes back to the 3D tab.
    if (plan)
        openPlanTab(m_levels->activeStorey());
    else
        m_dock->raise(QStringLiteral("3d"));
}

void MainWindow::buildModelingToolbar()
{
    // The tools' fields (type, heights, roof, length): a strip above the active view (D71).
    m_toolOptions = new ToolOptionsBar(this);
    ToolOptionsBar* bar = m_toolOptions;
    // File Edit View Model Graphics Versions Help (D75): Model goes before Graphics.
    auto* model = new QMenu(tr("&Model"), m_menuBar);
    m_menuBar->insertMenu(m_graphicsMenu->menuAction(), model);
    m_wallTool = new WallTool(this);
    m_polygonTool = new PolygonTool(this);
    m_hostTool = new HostTool(this);
    m_twoPointTool = new TwoPointTool(this);
    m_rotateTool = new RotateTool(this);
    m_gripTool = new GripTool(this);
    m_measure = new MeasureController([this](double m) { return formatLength(m); },
        [this](double a) { return formatArea(a); }, this);
    connect(m_measure, &MeasureController::message, this, [this](const QString& text) {
        if (m_tool == Tool::Measure)
            m_status->showMessage(text);
    });

    struct Def {
        Tool tool;
        const char* name;
        QString text;
        QKeyCombination key;
        QString tip;
    };
    const Def defs[] = {
        {Tool::Wall, "actionWallTool", tr("&Wall"), Qt::Key_W,
            tr("Draw walls: click points, type a length + Enter, Esc to finish. Shift: right angles.")},
        {Tool::Slab, "actionSlabTool", tr("&Slab"), Qt::Key_S,
            tr("Draw a slab outline: click points, click the first point or press Enter to close, Esc to cancel")},
        {Tool::Door, "actionDoorTool", tr("&Door"), Qt::Key_D, tr("Place doors: click on a wall")},
        {Tool::Window, "actionWindowTool", tr("Wi&ndow"), Qt::Key_N, tr("Place windows: click on a wall")},
        {Tool::Column, "actionColumnTool", tr("&Column"), Qt::Key_K,
            tr("Place columns: click a point (snaps to grid crossings); Shift turns it 90 degrees")},
        {Tool::Beam, "actionBeamTool", tr("&Beam"), Qt::Key_J,
            tr("Draw a beam: click its two ends; its top is at the level plus the height field")},
        {Tool::CurtainWall, "actionCurtainWallTool", tr("Curtain &wall"), QKeyCombination::fromCombined(0),
            tr("Draw a curtain wall: click its two ends; height from the field, mullions every 1.5 m")},
        {Tool::Grid, "actionGridTool", tr("&Grid line"), Qt::Key_G,
            tr("Draw a grid line: click its two ends (tags A, B... and 1, 2... are automatic)")},
        {Tool::Move, "actionMoveTool", tr("&Move"), Qt::Key_M,
            tr("Move the selection: click a base point, then where it goes; joined walls follow (Ctrl: detach)")},
        {Tool::Rotate, "actionRotateTool", tr("&Rotate"), Qt::Key_R,
            tr("Rotate the selection: click the centre, a reference, then the new direction (or type degrees)")},
        {Tool::Stretch, "actionStretchTool", tr("S&tretch wall"), Qt::Key_E,
            tr("Stretch a wall: click near one of its ends, then click its new position (or type the length)")},
        {Tool::Split, "actionSplitTool", tr("Spli&t"), QKeyCombination(Qt::SHIFT, Qt::Key_S),
            tr("Split a wall or beam in two where you click; doors and windows stay where they are (Ctrl: pieces unjoined)")},
        {Tool::Trim, "actionTrimTool", tr("Trim/e&xtend"), QKeyCombination(Qt::SHIFT, Qt::Key_T),
            tr("Trim or extend walls and beams to a boundary, or two to their corner; click the side to keep")},
        {Tool::Join, "actionJoinTool", tr("&Join"), QKeyCombination(Qt::SHIFT, Qt::Key_J),
            tr("Join two walls that meet (L or T), merge two in line of the same type, or unjoin them")},
        {Tool::Stair, "actionStairTool", tr("S&tair"), Qt::Key_T,
            tr("Draw a stair (straight, L, U or by sketch) or a ramp; a stair goes up to the next level")},
        {Tool::Railing, "actionRailingTool", tr("Ra&iling"), QKeyCombination::fromCombined(0),
            tr("Railings on both sides of a clicked stair or ramp (they follow it), or along a clicked path")},
        {Tool::SlabOpening, "actionSlabOpeningTool", tr("Slab &opening"), Qt::Key_O,
            tr("Cut a hole in the selected slab: draw its outline like a slab")},
        {Tool::PlaceModel, "actionPlaceModelTool", tr("Place mo&del"), Qt::Key_U,
            tr("Place a model (an apartment drawn once) on this level: click where its origin goes; Shift turns it 90 degrees")},
        {Tool::Text, "actionTextTool", tr("Te&xt label"), Qt::Key_A, tr("Put a text label on the plan: click where it goes")},
        {Tool::Dimension, "actionDimensionTool", tr("Dimensi&on"), Qt::Key_Q,
            tr("Dimension: click the two points to measure, then where the dimension line goes")},
        {Tool::Mark, "actionMarkTool", tr("Mar&k"), Qt::Key_X, tr("Mark something on the plan: a circle with a tag")},
        {Tool::Leader, "actionLeaderTool", tr("&Leader"), QKeyCombination(Qt::SHIFT, Qt::Key_A),
            tr("Leader: click what it points at, then where its text goes")},
        {Tool::Roof, "actionRoofTool", tr("Roo&f"), QKeyCombination(Qt::SHIFT, Qt::Key_R),
            tr("Roof: draw its eaves outline like a slab; flat, shed, gable or hip with the pitch from the toolbar")},
        {Tool::Room, "actionRoomTool", tr("R&oom"), Qt::Key_Z,
            tr("Room: click inside walls; the room takes the shape they enclose and shows its name, number and area")},
        {Tool::RoomSeparator, "actionRoomSeparatorTool", tr("Room se&parator"), QKeyCombination::fromCombined(0),
            tr("Draw a line that bounds rooms where there is no wall: click points, Enter or double click to end it")},
        {Tool::Area, "actionAreaTool", tr("&Area"), QKeyCombination::fromCombined(0),
            tr("Draw an area with its tag: click its outline, or Alt+click inside walls")},
        {Tool::Section, "actionSectionTool", tr("Sect&ion"), Qt::Key_V,
            tr("Section: click the two ends of the section line, then the side it looks at")},
        {Tool::Elevation, "actionElevationTool", tr("&Elevation"), QKeyCombination(Qt::SHIFT, Qt::Key_V),
            tr("Elevation: click the two ends of the elevation line, then the side it looks at")},
        {Tool::Detail, "actionDetailTool", tr("&Detail"), QKeyCombination::fromCombined(0),
            tr("Detail: click the corners of the area to enlarge, then Enter; the scale is in the options bar")},
        {Tool::Measure, "actionMeasureTool", tr("Mea&sure"), QKeyCombination(Qt::SHIFT, Qt::Key_M),
            tr("Measure distances, angles and areas: click points (they snap); Enter stops, Esc clears. Changes nothing")},
        {Tool::Line, "actionLineTool", tr("L&ine"), QKeyCombination(Qt::SHIFT, Qt::Key_L),
            tr("Draw a 2D line on the plan: click its two ends, or type a length (length<angle)")},
        {Tool::Polyline, "actionPolylineTool", tr("&Polyline"), QKeyCombination(Qt::SHIFT, Qt::Key_Y),
            tr("Draw a 2D polyline: click points; click the first point to close it, Enter or double click to end it")},
        {Tool::ArcCircle, "actionArcTool", tr("&Arc/circle"), QKeyCombination(Qt::SHIFT, Qt::Key_C),
            tr("Draw a 2D circle (centre and radius) or arc (three points, or centre, start and end)")},
        {Tool::Rectangle, "actionRectangleTool", tr("Rec&tangle"), QKeyCombination(Qt::SHIFT, Qt::Key_E),
            tr("Draw a 2D rectangle: click two opposite corners, or type width;height")},
        {Tool::Fill, "actionFillTool", tr("&Fill"), QKeyCombination(Qt::SHIFT, Qt::Key_F),
            tr("Draw a fill (hatch): click its outline; Alt+click inside a closed polyline, rectangle or circle to fill it")},
        // D87: the annotation pack (MarkupTools.cpp)
        {Tool::Tag, "actionTagTool", tr("Ta&g"), QKeyCombination(Qt::SHIFT, Qt::Key_G),
            tr("Tag an element: click a door, window, wall or room; the tag shows its values and follows it")},
        {Tool::NorthArrow, "actionNorthArrowTool", tr("&North arrow"), QKeyCombination::fromCombined(0),
            tr("Place a north arrow: it points to the project's true north")},
        {Tool::ScaleBar, "actionScaleBarTool", tr("Scale &bar"), QKeyCombination::fromCombined(0), tr("Place a scale bar of the drawing scale")},
        {Tool::Cloud, "actionCloudTool", tr("Revision &cloud"), QKeyCombination::fromCombined(0),
            tr("Draw a revision cloud: click its outline; the revision goes in its triangle")},
        {Tool::AngleDimension, "actionAngleDimensionTool", tr("An&gle dimension"), QKeyCombination::fromCombined(0),
            tr("Angle dimension: click the vertex, a point on each side, then where the arc goes")},
        {Tool::RadialDimension, "actionRadialDimensionTool", tr("&Radius/diameter"), QKeyCombination::fromCombined(0),
            tr("Radius or diameter: click the centre, a point on the circle, then where the text goes")},
        {Tool::LevelDimension, "actionLevelDimensionTool", tr("&Level/spot elevation"), QKeyCombination::fromCombined(0),
            tr("Level dimension or spot elevation: click the point (it measures the slab below, or the level)")},
        {Tool::Object, "actionObjectTool", tr("O&bject"), QKeyCombination(Qt::SHIFT, Qt::Key_O),
            tr("Place a library object (furniture, sanitary, kitchen, trees...): pick it in the Library panel, click where it goes; Tab turns it 90 degrees")},
    };
    for (const Def& d : defs) {
        // shown in the tool palette (D71) and the Model menu; the palette gives it its icon (D90)
        auto* a = new QAction(d.text, this);
        a->setObjectName(QLatin1String(d.name));
        a->setShortcut(d.key);
        a->setCheckable(true);
        a->setToolTip(d.tip);
        model->addAction(a);
        const Tool tool = d.tool;
        connect(a, &QAction::triggered, this, [this, tool](bool on) { setTool(on ? tool : Tool::None); });
        m_toolActions.insert(int(d.tool), a);
    }
    QAction* magicWand = model->addAction(tr("Fill from selected &shape")); // D165
    magicWand->setObjectName(QStringLiteral("actionFillFromShape"));
    magicWand->setToolTip(tr("Fill the selected closed polyline, circle or fill (magic wand)"));
    connect(magicWand, &QAction::triggered, this, &MainWindow::fillFromShape);
    QAction* makeBlock = model->addAction(tr("Create 2D &block...")); // D196
    makeBlock->setObjectName(QStringLiteral("actionMake2DBlock"));
    makeBlock->setToolTip(tr("Save the selected drafting shapes as a reusable block"));
    connect(makeBlock, &QAction::triggered, this, [this] {
        if (m_selection.isEmpty()) {
            m_status->showMessage(tr("Select the drafting shapes to save as a block"));
            return;
        }
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("Create 2D block"), tr("Block name:"),
                                                   QLineEdit::Normal, QString(), &ok).trimmed();
        if (!ok || name.isEmpty())
            return;
        const QJsonObject r = bridge("save_block", {name, jsonList(m_selection)});
        if (!r.value("ok").toBool()) {
            showError(tr("Create 2D block"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("2D block \"%1\" saved").arg(name));
    });
    QAction* insertBlock = model->addAction(tr("Insert 2D b&lock...")); // D196
    insertBlock->setObjectName(QStringLiteral("actionInsert2DBlock"));
    insertBlock->setToolTip(tr("Place a saved 2D block where you click"));
    connect(insertBlock, &QAction::triggered, this, &MainWindow::insertBlockCommand); // click in the view (QolTools.cpp)
    // W16: free sketch on a worksheet, then convert to model elements.
    model->addSeparator();
    QAction* newSketch = model->addAction(tr("New &sketch..."));
    newSketch->setObjectName(QStringLiteral("actionNewSketch"));
    newSketch->setToolTip(tr("A worksheet at a chosen height for free 2D drawing; convert its lines to walls, slabs or roofs"));
    connect(newSketch, &QAction::triggered, this, &MainWindow::createSketchCommand);
    QAction* wallFromFace = model->addAction(tr("Wall from &face...")); // W16.4
    wallFromFace->setObjectName(QStringLiteral("actionWallFromFace"));
    wallFromFace->setToolTip(tr("Create a wall along the base of a picked vertical face"));
    connect(wallFromFace, &QAction::triggered, this, [this] { faceBuildCommand(QStringLiteral("wall")); });
    QAction* curtainFromFace = model->addAction(tr("&Curtain wall from face...")); // W8.3
    curtainFromFace->setObjectName(QStringLiteral("actionCurtainFromFace"));
    curtainFromFace->setToolTip(tr("Create a curtain wall along the base of a picked vertical face"));
    connect(curtainFromFace, &QAction::triggered, this, [this] { faceBuildCommand(QStringLiteral("curtain")); });
    QAction* slabFromFace = model->addAction(tr("Slab from f&ace..."));
    slabFromFace->setObjectName(QStringLiteral("actionSlabFromFace"));
    slabFromFace->setToolTip(tr("Create a slab from a picked horizontal face"));
    connect(slabFromFace, &QAction::triggered, this, [this] { faceBuildCommand(QStringLiteral("slab")); });
    QAction* roofFromFace = model->addAction(tr("Roof from fa&ce..."));
    roofFromFace->setObjectName(QStringLiteral("actionRoofFromFace"));
    roofFromFace->setToolTip(tr("Create a flat roof from a picked horizontal face"));
    connect(roofFromFace, &QAction::triggered, this, [this] { faceBuildCommand(QStringLiteral("roof")); });
    QAction* paintFace = model->addAction(tr("&Paint face...")); // W12.5
    paintFace->setObjectName(QStringLiteral("actionPaintFace"));
    paintFace->setToolTip(tr("Paint a picked planar face with a building material"));
    connect(paintFace, &QAction::triggered, this, &MainWindow::paintFaceCommand);
    QAction* splitFace = model->addAction(tr("Split &face...")); // W12.5
    splitFace->setObjectName(QStringLiteral("actionSplitFace"));
    splitFace->setToolTip(tr("Split a picked planar face into two painted regions"));
    connect(splitFace, &QAction::triggered, this, &MainWindow::splitFaceCommand);
    QAction* workPlanes = model->addAction(tr("&Work planes..."));
    workPlanes->setObjectName(QStringLiteral("actionWorkPlanes"));
    workPlanes->setToolTip(tr("Save a named plane from a face and start sketches on it"));
    connect(workPlanes, &QAction::triggered, this, &MainWindow::workPlanesCommand);
    QAction* convertSketch = model->addAction(tr("&Convert sketch..."));
    convertSketch->setObjectName(QStringLiteral("actionConvertSketch"));
    convertSketch->setToolTip(tr("Turn the active sketch's lines into walls, or its closed loops into a slab or a flat roof"));
    connect(convertSketch, &QAction::triggered, this, &MainWindow::convertSketchCommand);
    QAction* updateSketch = model->addAction(tr("&Update sketch"));
    updateSketch->setObjectName(QStringLiteral("actionUpdateSketch"));
    updateSketch->setToolTip(tr("Re-run the sketch's last conversion after its lines changed"));
    connect(updateSketch, &QAction::triggered, this, &MainWindow::updateSketchCommand);
    QAction* convert2D = model->addAction(tr("Convert selected &2D..."));
    convert2D->setObjectName(QStringLiteral("actionConvert2D"));
    convert2D->setToolTip(tr("Turn selected 2D lines into walls, or selected closed loops into a slab or a flat roof"));
    connect(convert2D, &QAction::triggered, this, &MainWindow::convert2DCommand);
    QAction* newLegend = model->addAction(tr("New &legend view...")); // W5.7
    newLegend->setObjectName(QStringLiteral("actionNewLegendView"));
    newLegend->setToolTip(tr("A free-form worksheet for symbols and text that can be placed on sheets"));
    connect(newLegend, &QAction::triggered, this, &MainWindow::newLegendViewCommand);
    QAction* placeLegend = model->addAction(tr("Place legend &view...")); // W5.7
    placeLegend->setObjectName(QStringLiteral("actionPlaceLegendView"));
    placeLegend->setToolTip(tr("Place a legend view's drawing on a sheet"));
    connect(placeLegend, &QAction::triggered, this, &MainWindow::placeLegendViewCommand);
    QAction* matchline = model->addAction(tr("&Matchline from selection")); // W5.6
    matchline->setObjectName(QStringLiteral("actionMatchline"));
    matchline->setToolTip(tr("Mark a selected line as a matchline with a label"));
    connect(matchline, &QAction::triggered, this, &MainWindow::matchlineFromSelectionCommand);
    QAction* modelLine = model->addAction(tr("Convert to &model line")); // W12.4
    modelLine->setObjectName(QStringLiteral("actionModelLine"));
    modelLine->setToolTip(tr("Turn selected 2D lines or polylines into 3D model lines"));
    connect(modelLine, &QAction::triggered, this, &MainWindow::modelLineFromSelectionCommand);
    QAction* symbolicLine = model->addAction(tr("Symbolic line from &shape...")); // W12.4
    symbolicLine->setObjectName(QStringLiteral("actionSymbolicLine"));
    symbolicLine->setToolTip(tr("A view-only line attached to an element, shown in plans and details only"));
    connect(symbolicLine, &QAction::triggered, this, &MainWindow::symbolicLineFromSelectionCommand);
    QAction* pickLines = model->addAction(tr("Pick &lines from selection"));
    pickLines->setObjectName(QStringLiteral("actionPickLines"));
    pickLines->setToolTip(tr("Trace selected walls, slabs and roofs onto the active sketch"));
    connect(pickLines, &QAction::triggered, this, &MainWindow::pickLinesCommand);
    QAction* createAssembly = model->addAction(tr("Create &assembly..."));
    createAssembly->setObjectName(QStringLiteral("actionCreateAssembly"));
    createAssembly->setToolTip(tr("Group selected elements of one level into an IFC assembly"));
    connect(createAssembly, &QAction::triggered, this, &MainWindow::createAssemblyCommand);
    QAction* assemblies = model->addAction(tr("&Assemblies..."));
    assemblies->setObjectName(QStringLiteral("actionAssemblies"));
    assemblies->setToolTip(tr("List assemblies and delete them, keeping their members"));
    connect(assemblies, &QAction::triggered, this, &MainWindow::assembliesCommand);
    QAction* divideParts = model->addAction(tr("Divide &parts...")); // W4.3
    divideParts->setObjectName(QStringLiteral("actionDivideParts"));
    divideParts->setToolTip(tr("Split selected walls by length or slabs/roofs into strips"));
    connect(divideParts, &QAction::triggered, this, &MainWindow::dividePartsCommand);
    QAction* mergeParts = model->addAction(tr("&Merge parts"));
    mergeParts->setObjectName(QStringLiteral("actionMergeParts"));
    mergeParts->setToolTip(tr("Remove the parts of selected elements and restore their own body"));
    connect(mergeParts, &QAction::triggered, this, &MainWindow::mergePartsCommand);
    QAction* toggleParts = model->addAction(tr("Toggle parts &display")); // W4.4
    toggleParts->setObjectName(QStringLiteral("actionToggleParts"));
    toggleParts->setToolTip(tr("Show the parts or the original body of the selected divided elements"));
    connect(toggleParts, &QAction::triggered, this, &MainWindow::togglePartsCommand);
    QAction* massingBox = model->addAction(tr("Massing &box...")); // D201
    massingBox->setObjectName(QStringLiteral("actionMassingBox"));
    massingBox->setToolTip(tr("A conceptual massing box on the active level, with floor-area totals"));
    connect(massingBox, &QAction::triggered, this, &MainWindow::massingBoxCommand); // click in the view (QolTools.cpp)
    QAction* pushPull = model->addAction(tr("&Push/pull...")); // D220
    pushPull->setObjectName(QStringLiteral("actionPushPull"));
    pushPull->setToolTip(tr("Push or pull a face of a massing box or a triangulated mesh"));
    connect(pushPull, &QAction::triggered, this, &MainWindow::pushPullCommand); // click in the view (QolTools.cpp)
    QAction* energyAction = model->addAction(tr("&Energy and daylight...")); // D222
    energyAction->setObjectName(QStringLiteral("actionEnergyReport"));
    energyAction->setToolTip(tr("Early-stage heating, lighting and daylight estimate from the model envelope"));
    connect(energyAction, &QAction::triggered, this, [this] {
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Energy and daylight"));
        dialog.resize(820, 560);
        auto* layout = new QVBoxLayout(&dialog);
        auto* table = new QTableWidget(&dialog);
        table->setColumnCount(7);
        table->setHorizontalHeaderLabels({tr("Level"), tr("Floor m²"), tr("Glazing %"),
            tr("Heating kWh"), tr("Lighting kWh"), tr("Daylight %"), tr("Notes")});
        table->horizontalHeader()->setStretchLastSection(true);
        table->setEditTriggers(QAbstractItemView::NoEditTriggers);
        layout->addWidget(table, 1);
        auto* totalLabel = new QLabel(&dialog);
        layout->addWidget(totalLabel);
        auto* note = new QLabel(tr("Steady-state early-stage estimate, not a compliance calculation."), &dialog);
        note->setWordWrap(true);
        layout->addWidget(note);
        auto* settingsBox = new QGroupBox(tr("Inputs"), &dialog);
        auto* form = new QFormLayout(settingsBox);
        layout->addWidget(settingsBox);
        const QJsonObject initial = bridge("energy_settings").value("settings").toObject();
        auto spin = [&](const char* key, double lo, double hi, double step) {
            auto* box = new QDoubleSpinBox(&dialog);
            box->setRange(lo, hi);
            box->setDecimals(2);
            box->setSingleStep(step);
            box->setValue(initial.value(QLatin1String(key)).toDouble());
            box->setObjectName(QStringLiteral("energy_") + QLatin1String(key));
            return box;
        };
        auto* wallU = spin("wall_u", 0.0, 5.0, 0.05);
        auto* roofU = spin("roof_u", 0.0, 5.0, 0.05);
        auto* floorU = spin("floor_u", 0.0, 5.0, 0.05);
        auto* windowU = spin("window_u", 0.0, 5.0, 0.1);
        auto* transmittance = spin("glazing_transmittance", 0.0, 1.0, 0.05);
        auto* airChanges = spin("air_changes", 0.0, 20.0, 0.1);
        auto* degreeDays = spin("heating_degree_days", 0.0, 10000.0, 100.0);
        auto* lightingPower = spin("lighting_power_density", 0.0, 50.0, 0.5);
        auto* occupancy = spin("occupancy_hours", 0.0, 8760.0, 100.0);
        auto* units = new QWidget(settingsBox);
        auto* unitRow = new QHBoxLayout(units);
        unitRow->setContentsMargins(0, 0, 0, 0);
        struct Field { const char* label; QDoubleSpinBox* box; };
        for (const Field& field : {Field{QT_TR_NOOP("Wall U (W/m²K)"), wallU},
                 Field{QT_TR_NOOP("Roof U"), roofU}, Field{QT_TR_NOOP("Floor U"), floorU},
                 Field{QT_TR_NOOP("Window U"), windowU}, Field{QT_TR_NOOP("Glazing transmittance"), transmittance},
                 Field{QT_TR_NOOP("Air changes/h"), airChanges}, Field{QT_TR_NOOP("Heating degree days"), degreeDays},
                 Field{QT_TR_NOOP("Lighting W/m²"), lightingPower}, Field{QT_TR_NOOP("Occupied h/year"), occupancy}})
            unitRow->addWidget(new QLabel(tr(field.label) + QStringLiteral(":"), units)), unitRow->addWidget(field.box);
        form->addRow(units);
        auto* save = new QPushButton(tr("Save and recalculate"), &dialog);
        form->addRow(save);
        auto refresh = [&] {
            const QJsonObject report = bridge("energy_report");
            if (!report.value("ok").toBool()) {
                totalLabel->setText(report.value("error").toString());
                return;
            }
            const QJsonArray levels = report.value("levels").toArray();
            table->setRowCount(levels.size());
            for (int i = 0; i < levels.size(); ++i) {
                const QJsonObject row = levels[i].toObject();
                table->setItem(i, 0, new QTableWidgetItem(row.value("name").toString()));
                table->setItem(i, 1, new QTableWidgetItem(QString::number(row.value("floor_area").toDouble(), 'f', 1)));
                table->setItem(i, 2, new QTableWidgetItem(QString::number(row.value("glazing_ratio").toDouble() * 100.0, 'f', 1)));
                table->setItem(i, 3, new QTableWidgetItem(QString::number(row.value("heating_kwh").toDouble(), 'f', 0)));
                table->setItem(i, 4, new QTableWidgetItem(QString::number(row.value("lighting_kwh").toDouble(), 'f', 0)));
                table->setItem(i, 5, new QTableWidgetItem(QString::number(row.value("daylight_factor").toDouble(), 'f', 1)));
                QStringList notes;
                for (const auto& warning : row.value("warnings").toArray())
                    notes << warning.toString();
                auto* noteItem = new QTableWidgetItem(notes.join(QStringLiteral("; ")));
                noteItem->setToolTip(notes.join(QStringLiteral("\n")));
                table->setItem(i, 6, noteItem);
            }
            const QJsonObject total = report.value("total").toObject();
            totalLabel->setText(tr("Total: %1 m² floor, %2 kWh heating, %3 kWh lighting")
                                    .arg(total.value("floor_area").toDouble(), 0, 'f', 1)
                                    .arg(total.value("heating_kwh").toDouble(), 0, 'f', 0)
                                    .arg(total.value("lighting_kwh").toDouble(), 0, 'f', 0));
        };
        connect(save, &QPushButton::clicked, &dialog, [&] {
            QJsonObject values{{"wall_u", wallU->value()}, {"roof_u", roofU->value()},
                {"floor_u", floorU->value()}, {"window_u", windowU->value()},
                {"glazing_transmittance", transmittance->value()}, {"air_changes", airChanges->value()},
                {"heating_degree_days", degreeDays->value()}, {"lighting_power_density", lightingPower->value()},
                {"occupancy_hours", occupancy->value()}};
            const QJsonObject r = bridge("set_energy_settings",
                {QString::fromUtf8(QJsonDocument(values).toJson(QJsonDocument::Compact))});
            if (!r.value("ok").toBool()) {
                showError(tr("Energy and daylight"), r.value("error").toString());
                return;
            }
            setWindowModified(isDirty());
            refresh();
        });
        auto* close = new QPushButton(tr("Close"), &dialog);
        connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
        layout->addWidget(close, 0, Qt::AlignRight);
        refresh();
        dialog.exec();
    });
    QAction* scriptsAction = model->addAction(tr("&Visual scripts...")); // D223
    scriptsAction->setObjectName(QStringLiteral("actionVisualScripts"));
    scriptsAction->setToolTip(tr("Run a saved linear script of model operations as one undo step"));
    connect(scriptsAction, &QAction::triggered, this, &MainWindow::visualScriptsDialog);
    QAction* analyticalAction = model->addAction(tr("&Analytical model...")); // D224
    analyticalAction->setObjectName(QStringLiteral("actionAnalyticalModel"));
    analyticalAction->setToolTip(tr("Derive an IFC structural analysis model from columns, beams, slabs and roofs"));
    connect(analyticalAction, &QAction::triggered, this, &MainWindow::analyticalModelDialog);
    QAction* aiAction = model->addAction(tr("AI &visualiser...")); // D225
    aiAction->setObjectName(QStringLiteral("actionAIVisualiser"));
    aiAction->setToolTip(tr("Turn a sketch into a rendered image through a configured image model"));
    connect(aiAction, &QAction::triggered, this, &MainWindow::aiVisualiserDialog);
    QAction* skylight = model->addAction(tr("S&kylight...")); // D209
    skylight->setObjectName(QStringLiteral("actionSkylight"));
    skylight->setToolTip(tr("A horizontal window filling an opening in the selected slab"));
    connect(skylight, &QAction::triggered, this, &MainWindow::skylightCommand); // click in the view (QolTools.cpp)
    QAction* cornerWindow = model->addAction(tr("&Corner window...")); // D210
    cornerWindow->setObjectName(QStringLiteral("actionCornerWindow"));
    cornerWindow->setToolTip(tr("Two windows meeting at the corner of the two selected walls"));
    connect(cornerWindow, &QAction::triggered, this, [this] {
        if (m_selection.size() != 2) {
            m_status->showMessage(tr("Select the two walls that meet at the corner"));
            return;
        }
        const QJsonArray types = bridge("opening_types", {"window"}).value("types").toArray();
        if (types.isEmpty()) {
            m_status->showMessage(tr("No window types yet"));
            return;
        }
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Corner window"));
        auto* form = new QFormLayout(&dialog);
        auto* type = new QComboBox(&dialog);
        for (const auto& v : types) {
            const QJsonObject t = v.toObject();
            type->addItem(t.value("name").toString(), t.value("guid").toString());
        }
        auto spin = [&](double value) {
            auto* box = new LengthSpinBox(&dialog);
            box->setRange(0.0, 50.0);
            box->setValue(value);
            return box;
        };
        auto* width = spin(1.2);
        auto* height = spin(1.5);
        auto* sill = spin(0.9);
        form->addRow(tr("Type:"), type);
        form->addRow(tr("Width:"), width);
        form->addRow(tr("Height:"), height);
        form->addRow(tr("Sill:"), sill);
        auto* cornerButtons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
        form->addRow(cornerButtons);
        connect(cornerButtons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
        connect(cornerButtons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
        if (dialog.exec() != QDialog::Accepted)
            return;
        auto num = [](double v) { return QString::number(v, 'g', 17); };
        const QJsonObject r = bridge("create_corner_window", {m_selection[0], m_selection[1],
            type->currentData().toString(), num(width->value()), num(height->value()), num(sill->value())});
        if (!r.value("ok").toBool()) {
            showError(tr("Corner window"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        QStringList inserted;
        for (const auto& v : r.value("guids").toArray())
            inserted << v.toString();
        m_viewport->selectGuids(inserted);
        setSelection(inserted);
        m_status->showMessage(tr("Corner window added"));
    });
    QAction* costEstimate = model->addAction(tr("Cost &estimate...")); // D213
    costEstimate->setObjectName(QStringLiteral("actionCostEstimate"));
    costEstimate->setToolTip(tr("Set rates by type and see the bill of quantities and total"));
    connect(costEstimate, &QAction::triggered, this, [this] {
        const QJsonObject estimate = bridge("cost_estimate");
        if (!estimate.value("ok").toBool()) {
            showError(tr("Cost estimate"), estimate.value("error").toString());
            return;
        }
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Cost estimate"));
        auto* layout = new QVBoxLayout(&dialog);
        auto* table = new QTableWidget(&dialog);
        table->setColumnCount(5);
        table->setHorizontalHeaderLabels({tr("Type"), tr("Unit"), tr("Quantity"), tr("Rate"), tr("Cost")});
        const QJsonArray rows = estimate.value("rows").toArray();
        table->setRowCount(rows.size());
        for (int i = 0; i < rows.size(); ++i) {
            const QJsonObject r = rows.at(i).toObject();
            auto* typeItem = new QTableWidgetItem(r.value("type").toString());
            typeItem->setFlags(typeItem->flags() & ~Qt::ItemIsEditable);
            table->setItem(i, 0, typeItem);
            auto* unitBox = new QComboBox; // D400: what the price is for
            for (const char* unit : {"m3", "m2", "m", "pcs"})
                unitBox->addItem(QString::fromLatin1(unit));
            unitBox->setCurrentText(r.value("unit").toString());
            table->setCellWidget(i, 1, unitBox);
            auto* qty = new QTableWidgetItem(QString::number(r.value("quantity").toDouble(), 'f', 3));
            qty->setFlags(qty->flags() & ~Qt::ItemIsEditable);
            table->setItem(i, 2, qty);
            table->setItem(i, 3, new QTableWidgetItem(QString::number(r.value("rate").toDouble(), 'f', 2)));
            auto* costItem = new QTableWidgetItem(QString::number(r.value("cost").toDouble(), 'f', 2));
            costItem->setFlags(costItem->flags() & ~Qt::ItemIsEditable);
            table->setItem(i, 4, costItem);
        }
        table->resizeColumnsToContents();
        layout->addWidget(table);
        auto* total = new QLabel(&dialog);
        layout->addWidget(total);
        const auto unitOf = [table](int row) { return qobject_cast<QComboBox*>(table->cellWidget(row, 1))->currentText(); };
        const auto recalculate = [table, total] {
            double sum = 0.0;
            const QSignalBlocker block(table);
            for (int i = 0; i < table->rowCount(); ++i) {
                const double cost = table->item(i, 2)->text().toDouble() * table->item(i, 3)->text().toDouble();
                table->item(i, 4)->setText(QString::number(cost, 'f', 2));
                sum += cost;
            }
            total->setText(tr("Total: %1").arg(QString::number(sum, 'f', 2)));
        };
        recalculate();
        connect(table, &QTableWidget::itemChanged, &dialog, [recalculate](QTableWidgetItem* item) {
            if (item->column() == 3)
                recalculate();
        });
        for (int i = 0; i < rows.size(); ++i)
            connect(qobject_cast<QComboBox*>(table->cellWidget(i, 1)), &QComboBox::currentTextChanged, &dialog,
                [this, table, i, recalculate](const QString& unit) { // measured again in the new unit
                    const QString type = table->item(i, 0)->text();
                    const QString units = QString::fromUtf8(QJsonDocument(QJsonObject{{type, unit}}).toJson(QJsonDocument::Compact));
                    double quantity = 0.0;
                    for (const auto& v : bridge("cost_estimate", {units}).value("rows").toArray())
                        if (v.toObject().value("type").toString() == type)
                            quantity += v.toObject().value("quantity").toDouble();
                    table->item(i, 2)->setText(QString::number(quantity, 'f', 3));
                    recalculate();
                });
        auto* costButtons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
        layout->addWidget(costButtons);
        connect(costButtons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
        connect(costButtons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
        if (dialog.exec() != QDialog::Accepted)
            return;
        QJsonArray changes;
        for (int i = 0; i < table->rowCount(); ++i) {
            changes.append(QJsonObject{{"type", table->item(i, 0)->text()},
                {"rate", table->item(i, 3)->text().toDouble()}, {"unit", unitOf(i)}});
        }
        const QJsonObject r = bridge("set_cost_rates",
            {QString::fromUtf8(QJsonDocument(changes).toJson(QJsonDocument::Compact))});
        if (!r.value("ok").toBool()) {
            showError(tr("Cost estimate"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("Cost rates saved"));
    });
    QAction* sequence = model->addAction(tr("Construction s&equence...")); // D214
    sequence->setObjectName(QStringLiteral("actionConstructionSequence"));
    sequence->setToolTip(tr("Dated phases and the elements assigned to them (4D)"));
    connect(sequence, &QAction::triggered, this, [this] {
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Construction sequence"));
        auto* layout = new QVBoxLayout(&dialog);
        auto* table = new QTableWidget(&dialog);
        table->setColumnCount(5);
        table->setHorizontalHeaderLabels({tr("Phase"), tr("Start"), tr("End"), tr("Days"), tr("Elements")});
        table->setSelectionBehavior(QAbstractItemView::SelectRows);
        table->setEditTriggers(QAbstractItemView::NoEditTriggers);
        layout->addWidget(table);
        auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
        auto* add = buttons->addButton(tr("Add..."), QDialogButtonBox::ActionRole);
        auto* edit = buttons->addButton(tr("Edit..."), QDialogButtonBox::ActionRole);
        auto* del = buttons->addButton(tr("Delete"), QDialogButtonBox::ActionRole);
        auto* assign = buttons->addButton(tr("Assign selection"), QDialogButtonBox::ActionRole);
        layout->addWidget(buttons);
        QJsonArray phases;
        auto show = [&] {
            phases = bridge("phases").value("phases").toArray();
            table->setRowCount(phases.size());
            for (int i = 0; i < phases.size(); ++i) {
                const QJsonObject p = phases.at(i).toObject();
                table->setItem(i, 0, new QTableWidgetItem(p.value("name").toString()));
                table->setItem(i, 1, new QTableWidgetItem(p.value("start").toString()));
                table->setItem(i, 2, new QTableWidgetItem(p.value("end").toString()));
                const QDate start = QDate::fromString(p.value("start").toString(), Qt::ISODate);
                const QDate end = QDate::fromString(p.value("end").toString(), Qt::ISODate);
                table->setItem(i, 3, new QTableWidgetItem(QString::number(start.daysTo(end) + 1)));
                table->setItem(i, 4, new QTableWidgetItem(QString::number(p.value("count").toInt())));
            }
            table->resizeColumnsToContents();
        };
        auto editPhase = [&](bool isNew) {
            const int row = table->currentRow();
            if (!isNew && (row < 0 || row >= phases.size()))
                return;
            const QJsonObject current = isNew ? QJsonObject() : phases.at(row).toObject();
            QDialog phaseDialog(&dialog);
            phaseDialog.setWindowTitle(isNew ? tr("Add phase") : tr("Edit phase"));
            auto* form = new QFormLayout(&phaseDialog);
            auto* name = new QLineEdit(current.value("name").toString(), &phaseDialog);
            auto* start = new QDateEdit(QDate::fromString(current.value("start").toString(), Qt::ISODate), &phaseDialog);
            auto* end = new QDateEdit(QDate::fromString(current.value("end").toString(), Qt::ISODate), &phaseDialog);
            if (isNew) {
                start->setDate(QDate::currentDate());
                end->setDate(QDate::currentDate().addDays(7));
            }
            for (QDateEdit* d : {start, end}) {
                d->setCalendarPopup(true);
                d->setDisplayFormat(QStringLiteral("yyyy-MM-dd"));
            }
            form->addRow(tr("Name:"), name);
            form->addRow(tr("Start:"), start);
            form->addRow(tr("End:"), end);
            auto* okButtons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &phaseDialog);
            form->addRow(okButtons);
            connect(okButtons, &QDialogButtonBox::accepted, &phaseDialog, &QDialog::accept);
            connect(okButtons, &QDialogButtonBox::rejected, &phaseDialog, &QDialog::reject);
            if (phaseDialog.exec() != QDialog::Accepted)
                return;
            const QJsonObject r = bridge("save_phase", {name->text(), start->date().toString(Qt::ISODate),
                end->date().toString(Qt::ISODate), QString(), current.value("id").toString()});
            if (!r.value("ok").toBool()) {
                showError(tr("Phase"), r.value("error").toString());
                return;
            }
            show();
        };
        connect(add, &QPushButton::clicked, &dialog, [&] { editPhase(true); });
        connect(edit, &QPushButton::clicked, &dialog, [&] { editPhase(false); });
        connect(del, &QPushButton::clicked, &dialog, [&] {
            const int row = table->currentRow();
            if (row < 0 || row >= phases.size())
                return;
            const QJsonObject r = bridge("delete_phase", {phases.at(row).toObject().value("id").toString()});
            if (!r.value("ok").toBool()) {
                showError(tr("Delete phase"), r.value("error").toString());
                return;
            }
            afterEdit(r);
            show();
        });
        connect(assign, &QPushButton::clicked, &dialog, [&] {
            const int row = table->currentRow();
            if (row < 0 || row >= phases.size())
                return;
            if (m_selection.isEmpty()) {
                m_status->showMessage(tr("Select the elements first"));
                return;
            }
            const QJsonObject r = bridge("assign_phase", {jsonList(m_selection),
                phases.at(row).toObject().value("id").toString()});
            if (!r.value("ok").toBool()) {
                showError(tr("Assign phase"), r.value("error").toString());
                return;
            }
            afterEdit(r);
            show();
        });
        connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
        show();
        dialog.exec();
    });
    model->addSeparator();
    QAction* tagAllAction = model->addAction(tr("Tag &all untagged")); // D87
    tagAllAction->setObjectName(QStringLiteral("actionTagAll"));
    tagAllAction->setToolTip(tr("Tag the doors, windows and walls of this level that the view shows and have no tag"));
    connect(tagAllAction, &QAction::triggered, this, [this] {
        if (!m_levels->activeStorey().isEmpty())
            tagAll();
    });
    // D98: Archicad's Automatic Dimensioning: the selected walls' ends and openings, outside their faces.
    QAction* autoDims = model->addAction(tr("&Dimension selected walls..."));
    autoDims->setObjectName(QStringLiteral("actionAutoDimension"));
    autoDims->setToolTip(tr("A dimension chain along each selected wall: its ends and its doors' and windows' edges"));
    connect(autoDims, &QAction::triggered, this, [this] {
        bool ok = false;
        const double offset = askLength(this, tr("Dimension selected walls"),
            tr("Distance of the dimension line from the wall's outside face:"), 0.8, 0.0, 100.0, &ok);
        if (ok)
            autoDimension(offset);
    });
    // D158: one overall dimension across the selection's combined plan bounds.
    QAction* overallDim = model->addAction(tr("&Overall dimension..."));
    overallDim->setObjectName(QStringLiteral("actionOverallDimension"));
    overallDim->setToolTip(tr("One dimension across the selected elements' combined bounds"));
    connect(overallDim, &QAction::triggered, this, &MainWindow::overallDimensionDialog);
    // D166: a dimension chain between the level's grid axes.
    QAction* gridDim = model->addAction(tr("Dimension &grid..."));
    gridDim->setObjectName(QStringLiteral("actionGridDimension"));
    gridDim->setToolTip(tr("A dimension chain between the level's grid axes"));
    connect(gridDim, &QAction::triggered, this, [this] {
        bool ok = false;
        const double offset = askLength(this, tr("Dimension grid"),
            tr("Distance of the dimension line from the grid:"), 0.8, 0.0, 100.0, &ok);
        if (ok)
            gridDimension(offset);
    });
    model->addSeparator();
    model->addAction(m_levels->addLevelAction()); // D75: also in the level drop-down
    model->addAction(m_levels->levelsAction());   // D79: the levels table, also in the drop-down
    model->addAction(m_levels->newModelAction());
    QAction* copyAction = model->addAction(tr("Copy to &level..."));
    copyAction->setObjectName(QStringLiteral("actionCopyToLevel"));
    connect(copyAction, &QAction::triggered, this, &MainWindow::copyToLevelDialog);
    QAction* updateModels = model->addAction(tr("&Update model instances"));
    updateModels->setObjectName(QStringLiteral("actionUpdateModelInstances"));
    updateModels->setToolTip(tr("Apply the model's changes to every place it is used"));
    connect(updateModels, &QAction::triggered, this, &MainWindow::updateModelInstances);
    QAction* explode = model->addAction(tr("E&xplode model instance"));
    explode->setObjectName(QStringLiteral("actionExplodeInstance"));
    explode->setToolTip(tr("Unlink the selected instance: its elements become ordinary elements you can edit one by one"));
    connect(explode, &QAction::triggered, this, &MainWindow::explodeSelectedInstance);
    // D97: Archicad's Flip: the composite mirrors about the reference line (the outside skin changes side).
    QAction* flipAction = model->addAction(tr("&Flip walls"));
    flipAction->setObjectName(QStringLiteral("actionFlipWalls"));
    flipAction->setToolTip(tr("Mirror the selected walls' layers about their reference lines"));
    connect(flipAction, &QAction::triggered, this, [this] { flipWalls(m_selection); });
    QAction* curveWall = model->addAction(tr("&Curve wall..."));
    curveWall->setObjectName(QStringLiteral("actionCurveWall"));
    curveWall->setToolTip(tr("Curve one straight wall by a radius; its type, layer and properties stay"));
    connect(curveWall, &QAction::triggered, this, &MainWindow::curveWallCommand);
    QAction* straightenWall = model->addAction(tr("&Straighten wall"));
    straightenWall->setObjectName(QStringLiteral("actionStraightenWall"));
    straightenWall->setToolTip(tr("Replace one curved wall with the straight wall between its ends"));
    connect(straightenWall, &QAction::triggered, this, &MainWindow::straightenWallCommand);
    QAction* updateObjects = model->addAction(tr("Update library objects"));
    updateObjects->setObjectName(QStringLiteral("actionUpdateLibraryObjects"));
    updateObjects->setToolTip(tr("Regenerate every placed object whose library definition changed"));
    connect(updateObjects, &QAction::triggered, this, [this] { updateFromLibrary(true); });
    // D101: the Object Editor on a copy of the selected object's type (also in Properties, beside Edit...)
    QAction* customiseCopy = model->addAction(tr("Customise a copy of the object..."));
    customiseCopy->setObjectName(QStringLiteral("actionCustomiseObjectCopy"));
    customiseCopy->setToolTip(tr("A new library object made from the selected object's type, in the Object Editor"));
    connect(customiseCopy, &QAction::triggered, this, [this] { customiseObjectCopy(); });
    // D98: Archicad's Grid System: a rectangular set of grid axes at once.
    QAction* gridSystem = model->addAction(tr("Grid s&ystem..."));
    gridSystem->setObjectName(QStringLiteral("actionGridSystem"));
    gridSystem->setToolTip(tr("Several grid lines at once: numbered across, lettered along"));
    connect(gridSystem, &QAction::triggered, this, &MainWindow::gridSystemDialog);
    // D97: Archicad's Profile Manager: a closed shape drawn in 2D becomes a wall section (Properties > Profile).
    QAction* saveProfile = model->addAction(tr("Save shape as wall &profile..."));
    saveProfile->setObjectName(QStringLiteral("actionSaveWallProfile"));
    saveProfile->setToolTip(tr("Select a closed polyline, rectangle or fill drawn as a wall's section, then name it"));
    connect(saveProfile, &QAction::triggered, this, [this] {
        if (m_selection.size() != 1) {
            m_status->showMessage(tr("Select one closed shape: the wall's section"));
            return;
        }
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("Wall profile"), tr("Profile name:"), QLineEdit::Normal,
            QString(), &ok);
        if (ok && !name.trimmed().isEmpty())
            saveWallProfile(m_selection.first(), name.trimmed());
    });
    // D97: Archicad's junction override: the selected walls run through, stop, or their layers decide.
    QMenu* junctions = model->addMenu(tr("Wall &junctions"));
    junctions->setObjectName(QStringLiteral("menuJunctions"));
    const std::pair<const char*, QString> modes[] = {{"through", tr("Run &through at their joins")},
        {"butt", tr("&Stop at their joins")}, {"materials", tr("By building &materials")}};
    for (const auto& [mode, text] : modes) {
        QAction* a = junctions->addAction(text);
        a->setObjectName(QStringLiteral("actionJunction_") + QLatin1String(mode));
        connect(a, &QAction::triggered, this, [this, m = QString::fromLatin1(mode)] { setJunctions(m); });
    }
    QAction* heightAction = model->addAction(tr("Wall &height..."));
    heightAction->setObjectName(QStringLiteral("actionWallHeight"));
    connect(heightAction, &QAction::triggered, this, &MainWindow::wallHeightDialog);
    QAction* grade = model->addAction(tr("Grade to a &point...")); // W7.3
    grade->setObjectName(QStringLiteral("actionGradeToPoint"));
    grade->setToolTip(tr("Flatten a circular area of a terrain to an elevation"));
    connect(grade, &QAction::triggered, this, &MainWindow::gradeToPointCommand);
    QAction* gradeLine = model->addAction(tr("Grade to a &line...")); // W7.3
    gradeLine->setObjectName(QStringLiteral("actionGradeToLine"));
    gradeLine->setToolTip(tr("Flatten a corridor along a line to an elevation"));
    connect(gradeLine, &QAction::triggered, this, &MainWindow::gradeToLineCommand);
    QAction* slopeArrow = model->addAction(tr("Slope &arrow...")); // W7.3
    slopeArrow->setObjectName(QStringLiteral("actionSlopeArrow"));
    slopeArrow->setToolTip(tr("Add a downhill slope arrow with its percentage"));
    connect(slopeArrow, &QAction::triggered, this, &MainWindow::slopeArrowCommand);
    QAction* subregions = model->addAction(tr("Terrain &subregions...")); // W7.2
    subregions->setObjectName(QStringLiteral("actionSubregions"));
    subregions->setToolTip(tr("Named terrain regions with their own material, offset and cut/fill"));
    connect(subregions, &QAction::triggered, this, &MainWindow::subregionsCommand);
    QAction* sitePlan = model->addAction(tr("&Site plan...")); // W7.4
    sitePlan->setObjectName(QStringLiteral("actionSitePlan"));
    sitePlan->setToolTip(tr("A worksheet with terrain contours, property lines and a north arrow"));
    connect(sitePlan, &QAction::triggered, this, &MainWindow::sitePlanCommand);
    QAction* parcels = model->addAction(tr("Property &lines...")); // W7.1
    parcels->setObjectName(QStringLiteral("actionParcels"));
    parcels->setToolTip(tr("Closed parcel lines with area, perimeter and bearings"));
    connect(parcels, &QAction::triggered, this, &MainWindow::parcelsCommand);
    QAction* terrainAction = model->addAction(tr("Ter&rain...")); // site mesh from points or contours
    terrainAction->setObjectName(QStringLiteral("actionTerrain"));
    terrainAction->setToolTip(tr("Create a triangulated site mesh from survey points or contour polylines"));
    connect(terrainAction, &QAction::triggered, this, &MainWindow::terrainDialog);
    QAction* keynotesAction = model->addAction(tr("&Keynotes...")); // reusable keynote table
    keynotesAction->setObjectName(QStringLiteral("actionKeynotes"));
    keynotesAction->setToolTip(tr("Edit the keynote table used by keynote annotations"));
    connect(keynotesAction, &QAction::triggered, this, &MainWindow::keynotesDialog);
    QAction* padAction = model->addAction(tr("Building &pad...")); // D118: flatten a terrain
    padAction->setObjectName(QStringLiteral("actionBuildingPad"));
    padAction->setToolTip(tr("Flatten a polygonal part of a terrain to a building pad elevation"));
    connect(padAction, &QAction::triggered, this, &MainWindow::terrainPadDialog);
    QAction* linksAction = model->addAction(tr("&Links...")); // D117: linked models
    linksAction->setObjectName(QStringLiteral("actionLinks"));
    linksAction->setToolTip(tr("Update or remove the linked IFC references"));
    connect(linksAction, &QAction::triggered, this, &MainWindow::linksDialog);
    QAction* meshLinkAction = model->addAction(tr("Rhino/Grassho&pper link...")); // D221
    meshLinkAction->setObjectName(QStringLiteral("actionMeshLink"));
    meshLinkAction->setToolTip(tr("Keep a Rhino or Grasshopper mesh export in step with the model"));
    connect(meshLinkAction, &QAction::triggered, this, &MainWindow::meshLinksDialog);
    QAction* curtainAction = model->addAction(tr("Curtain &wall settings...")); // D116
    curtainAction->setObjectName(QStringLiteral("actionCurtainWallSettings"));
    curtainAction->setToolTip(tr("Height, mullion spacing and panel thickness of the selected curtain wall"));
    connect(curtainAction, &QAction::triggered, this, &MainWindow::curtainWallDialog);
    QAction* issuesAction = model->addAction(tr("&Issues...")); // BCF issue management
    issuesAction->setObjectName(QStringLiteral("actionIssues"));
    issuesAction->setToolTip(tr("Issues with viewpoints and comments; import and export BCF"));
    connect(issuesAction, &QAction::triggered, this, &MainWindow::issuesDialog);
    QAction* checkAction = model->addAction(tr("Chec&k model...")); // D81: the Checks panel (Checks.cpp)
    checkAction->setObjectName(QStringLiteral("actionCheckModel"));
    checkAction->setToolTip(tr("Schema validation, IDS, clash detection and model checks"));
    connect(checkAction, &QAction::triggered, this, [this] { checksPanel(); });
    QAction* typesAction = model->addAction(tr("&Type manager...")); // M2
    typesAction->setObjectName(QStringLiteral("actionTypeManager"));
    typesAction->setToolTip(tr("List the model's types, make one from the selection, assign, edit and update all"));
    connect(typesAction, &QAction::triggered, this, &MainWindow::openTypeManager);
    QAction* purgeTypesAction = model->addAction(tr("Purge unused t&ypes")); // M2
    purgeTypesAction->setObjectName(QStringLiteral("actionPurgeTypes"));
    purgeTypesAction->setToolTip(tr("Remove the types that no element uses"));
    connect(purgeTypesAction, &QAction::triggered, this, [this] {
        const QJsonObject r = bridge("purge_unused");
        if (!r.value("ok").toBool()) {
            showError(tr("Types"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("%n unused type(s) removed", nullptr, r.value("removed").toInt()));
    });
    QAction* classAction = model->addAction(tr("&Classifications...")); // M2
    classAction->setObjectName(QStringLiteral("actionClassifications"));
    classAction->setToolTip(tr("Uniclass, OmniClass and local classification systems and their codes"));
    connect(classAction, &QAction::triggered, this, &MainWindow::openClassifications);
    QAction* slabEdgeAction = model->addAction(tr("Add slab &edge")); // D109
    slabEdgeAction->setObjectName(QStringLiteral("actionAddSlabEdge"));
    slabEdgeAction->setToolTip(tr("Add a raised 2 cm x 20 cm edge (IfcMember) around the selected slabs"));
    connect(slabEdgeAction, &QAction::triggered, this, [this] { addSlabEdges(); });
    QAction* slopeAction = model->addAction(tr("Slab slo&pe...")); // D109
    slopeAction->setObjectName(QStringLiteral("actionSlabSlope"));
    slopeAction->setToolTip(tr("Tilt the selected slabs by a rise over run along X and Y (0 returns them flat)"));
    connect(slopeAction, &QAction::triggered, this, &MainWindow::slabSlopeDialog);
    QAction* sizeAction = model->addAction(tr("Door/window si&ze..."));
    sizeAction->setObjectName(QStringLiteral("actionOpeningSize"));
    connect(sizeAction, &QAction::triggered, this, &MainWindow::openingSizeDialog);
    QAction* slabFromWallsAction = model->addAction(tr("Slab from selected &walls"));
    slabFromWallsAction->setObjectName(QStringLiteral("actionSlabFromWalls"));
    connect(slabFromWallsAction, &QAction::triggered, this, [this] { slabFromWalls(m_selection); });
    QAction* ceilingAction = model->addAction(tr("C&eiling...")); // D156
    ceilingAction->setObjectName(QStringLiteral("actionCeiling"));
    ceilingAction->setToolTip(tr("Create an IfcCovering ceiling over a selected slab or a closed loop of selected walls"));
    connect(ceilingAction, &QAction::triggered, this, &MainWindow::ceilingDialog);
    QAction* wallOpeningAction = model->addAction(tr("Wall &opening...")); // D157
    wallOpeningAction->setObjectName(QStringLiteral("actionWallOpening"));
    wallOpeningAction->setToolTip(tr("Cut a rectangular hole through a selected wall without a door or window"));
    connect(wallOpeningAction, &QAction::triggered, this, &MainWindow::wallOpeningDialog);
    QAction* trimAction = model->addAction(tr("&Trim walls to roof"));
    trimAction->setObjectName(QStringLiteral("actionTrimToRoof"));
    trimAction->setToolTip(tr("Select a roof and walls: the walls reach up to the roof and stop at its underside"));
    connect(trimAction, &QAction::triggered, this, [this] { trimWallsToRoof(m_selection); });
    QAction* releaseAction = model->addAction(tr("&Release walls from roof"));
    releaseAction->setObjectName(QStringLiteral("actionReleaseFromRoof"));
    connect(releaseAction, &QAction::triggered, this, [this] { releaseWallsFromRoof(m_selection); });
    // D74: renovation status (Archicad keeps it under a menu; the views' right button navigates).
    model->addSeparator();
    QMenu* reno = model->addMenu(tr("Renovation &status"));
    reno->setObjectName(QStringLiteral("renovationMenu"));
    for (const QString& k : renovationKeys())
        connect(reno->addAction(renovationLabel(k)), &QAction::triggered, this, [this, k] { setRenovationStatus(k); });
    reno->addSeparator();
    QMenu* unmarkedMenu = reno->addMenu(tr("Mark unmarked elements as"));
    for (const QString& k : {QStringLiteral("existing"), QStringLiteral("demolish")})
        connect(unmarkedMenu->addAction(renovationLabel(k)), &QAction::triggered, this, [this, k] { markUnmarked(k); });

    // D97: Archicad's Favourites: saved settings of the active tool, first in its strip.
    m_favourites = new QToolButton(bar);
    m_favourites->setObjectName(QStringLiteral("favouritesButton"));
    m_favourites->setText(tr("Favourites"));
    m_favourites->setToolTip(tr("Favourites: apply saved settings of this tool, or save the current ones"));
    m_favourites->setPopupMode(QToolButton::InstantPopup);
    auto* favMenu = new QMenu(m_favourites);
    m_favourites->setMenu(favMenu);
    connect(favMenu, &QMenu::aboutToShow, this, [this, favMenu] {
        favMenu->clear();
        const QStringList names = favouriteNames();
        for (const QString& name : names)
            connect(favMenu->addAction(name), &QAction::triggered, this, [this, name] { applyFavourite(name); });
        if (names.isEmpty())
            favMenu->addAction(tr("(none for this tool yet)"))->setEnabled(false);
        favMenu->addSeparator();
        connect(favMenu->addAction(tr("Save current settings as...")), &QAction::triggered, this, [this] {
            bool ok = false;
            const QString name = QInputDialog::getText(this, tr("Favourites"), tr("Name:"), QLineEdit::Normal,
                QString(), &ok);
            if (ok && !name.trimmed().isEmpty())
                saveFavourite(name.trimmed());
        });
        if (!names.isEmpty()) {
            QMenu* remove = favMenu->addMenu(tr("Delete"));
            for (const QString& name : names)
                connect(remove->addAction(name), &QAction::triggered, this, [this, name] { deleteFavourite(name); });
        }
    });
    bar->addField(m_favourites);
    m_types = new QComboBox(bar);
    m_types->setObjectName(QStringLiteral("typeCombo"));
    m_types->setToolTip(tr("Type"));
    m_types->setSizeAdjustPolicy(QComboBox::AdjustToContents);
    m_types->setMinimumContentsLength(16);
    bar->addField(m_types);
    connect(m_types, &QComboBox::currentIndexChanged, this, [this] {
        m_hostTool->setWidth(currentType().value("width").toDouble(0.9));
        updateToolPreview();
    });
    m_wallHeight = new LengthSpinBox(bar);
    m_wallHeight->setObjectName(QStringLiteral("wallHeight"));
    m_wallHeight->setRange(0.1, 100.0);
    m_wallHeight->setSingleStep(0.1);
    m_wallHeight->setValue(3.0);
    m_wallHeight->setToolTip(tr("Wall height"));
    bar->addField(m_wallHeight);
    auto memberSpin = [&](const char* name, const QString& tip, double lo, double hi, double value,
                          const QString& suffix) {
        auto* box = new QDoubleSpinBox(bar);
        box->setObjectName(QLatin1String(name));
        box->setRange(lo, hi);
        box->setDecimals(2);
        box->setValue(value);
        box->setSuffix(suffix);
        box->setToolTip(tip);
        bar->addField(box);
        return box;
    };
    m_memberLeanX = memberSpin("memberLeanX", tr("Column top lean along X, or the beam's end rise"),
                               -50.0, 50.0, 0.0, QStringLiteral(" m"));
    m_memberLeanY = memberSpin("memberLeanY", tr("Column top lean along Y"), -50.0, 50.0, 0.0, QStringLiteral(" m"));
    m_memberTaper = memberSpin("memberTaper", tr("Top size as a fraction of the base (1 = straight)"),
                               0.05, 1.0, 1.0, QString());
    m_memberTop2 = memberSpin("memberTop2", tr("Beam second end rise above its first"), -50.0, 50.0, 0.0,
                              QStringLiteral(" m"));
    m_memberSegments = new QSpinBox(bar);
    m_memberSegments->setObjectName(QStringLiteral("memberSegments"));
    m_memberSegments->setRange(1, 20);
    m_memberSegments->setValue(1);
    m_memberSegments->setToolTip(tr("Precast segments"));
    bar->addField(m_memberSegments);
    // D97: where the clicked line is in the new wall (Archicad's reference line location).
    m_wallReference = new QComboBox(bar);
    m_wallReference->setObjectName(QStringLiteral("wallReference"));
    m_wallReference->setToolTip(tr("Reference line: where the line you draw lies in the wall"));
    const QStringList refLabels = {tr("Outside face"), tr("Centre"), tr("Inside face"), tr("Core outside"),
        tr("Core centre"), tr("Core inside")};
    const QStringList refKeys = {QStringLiteral("Outside face"), QStringLiteral("Centre"), QStringLiteral("Inside face"),
        QStringLiteral("Core outside"), QStringLiteral("Core centre"), QStringLiteral("Core inside")};
    for (int i = 0; i < refKeys.size(); ++i)
        m_wallReference->addItem(refLabels[i], refKeys[i]);
    connect(m_wallReference, &QComboBox::activated, this, [this] {
        // remembered with the project, like Archicad's tool settings
        bridge("set_project_settings", {QString::fromUtf8(QJsonDocument(QJsonObject{
            {"wall_reference_line", m_wallReference->currentData().toString()}}).toJson(QJsonDocument::Compact))});
        m_settings = bridge("project_settings").value("settings").toObject();
    });
    bar->addField(m_wallReference);
    // D97: Archicad's geometry method: straight walls, or curved ones (start, end, a point on the arc).
    m_wallGeometry = new QComboBox(bar);
    m_wallGeometry->setObjectName(QStringLiteral("wallGeometry"));
    m_wallGeometry->setToolTip(tr("Geometry method: straight walls, or curved ones (start, end, then a point on the arc)"));
    m_wallGeometry->addItem(tr("Straight"), QStringLiteral("straight"));
    m_wallGeometry->addItem(tr("Curved"), QStringLiteral("curved"));
    connect(m_wallGeometry, &QComboBox::currentIndexChanged, this, [this] {
        m_wallTool->setCurved(m_wallGeometry->currentData().toString() == QLatin1String("curved"));
        m_status->showMessage(m_wallTool->curved() ? tr("Curved walls: click the start, the end, then a point on the arc")
                                                   : tr("Straight walls"));
    });
    bar->addField(m_wallGeometry);
    // D168: the Slab tool's slope (rise over run) and an edge member around the new slab.
    auto slabSlope = [&](const char* name, const QString& tip) {
        auto* s = new QDoubleSpinBox(bar);
        s->setObjectName(QLatin1String(name));
        s->setRange(-1.0, 1.0);
        s->setDecimals(3);
        s->setSingleStep(0.01);
        s->setValue(0.0);
        s->setToolTip(tip);
        bar->addField(s);
        return s;
    };
    m_slabSlopeX = slabSlope("slabSlopeX", tr("Slope along X (rise over run; 0 is flat)"));
    m_slabSlopeY = slabSlope("slabSlopeY", tr("Slope along Y (rise over run; 0 is flat)"));
    m_slabEdge = new QCheckBox(tr("Edge"), bar);
    m_slabEdge->setObjectName(QStringLiteral("slabEdge"));
    m_slabEdge->setToolTip(tr("Add a raised edge member around the new slab"));
    bar->addField(m_slabEdge);
    // D97: Archicad's Gravity: a placed object sits on the slab under it.
    m_objectGravity = new QCheckBox(tr("Gravity"), bar);
    m_objectGravity->setObjectName(QStringLiteral("objectGravity"));
    m_objectGravity->setToolTip(tr("Place objects on the top of the slab under them"));
    bar->addField(m_objectGravity);
    // D97: an object dropped by a wall turns its back to the wall and stands against it.
    m_objectFit = new QCheckBox(tr("Fit to walls"), bar);
    m_objectFit->setObjectName(QStringLiteral("objectFitToWalls"));
    m_objectFit->setToolTip(tr("Near a wall, the object turns its back to the wall and stands against it"));
    m_objectFit->setChecked(true);
    bar->addField(m_objectFit);
    // D100: the version a click places (the same list as the quick switcher, a right click while placing).
    m_objectVersionCombo = new QComboBox(bar);
    m_objectVersionCombo->setObjectName(QStringLiteral("objectVersionCombo"));
    m_objectVersionCombo->setToolTip(tr("Version: what a click places (right-click in the view to switch it while placing)"));
    m_objectVersionCombo->setSizeAdjustPolicy(QComboBox::AdjustToContents);
    connect(m_objectVersionCombo, &QComboBox::currentIndexChanged, this, [this](int i) {
        const QString id = m_objectVersionCombo->itemData(i).toString();
        if (m_library && !m_library->currentObject().isEmpty() && id != QLatin1String("#custom"))
            setObjectVersion(m_library->currentObject(), id);
    });
    bar->addField(m_objectVersionCombo);
    m_roofKind = new QComboBox(bar);
    m_roofKind->setObjectName(QStringLiteral("roofKind"));
    m_roofKind->addItem(tr("Flat"), QStringLiteral("flat"));
    m_roofKind->addItem(tr("Shed"), QStringLiteral("shed"));
    m_roofKind->addItem(tr("Gable"), QStringLiteral("gable"));
    m_roofKind->addItem(tr("Hip"), QStringLiteral("hip"));
    m_roofKind->addItem(tr("Custom slopes"), QStringLiteral("custom")); // D204: free-form roof
    m_roofKind->setCurrentIndex(2);
    m_roofKind->setToolTip(tr("Roof kind; custom asks for a slope on each edge (0 = gable end)"));
    m_roofPitch = new QDoubleSpinBox(bar);
    m_roofPitch->setObjectName(QStringLiteral("roofPitch"));
    m_roofPitch->setRange(1.0, 85.0);
    m_roofPitch->setDecimals(1);
    m_roofPitch->setValue(30.0);
    m_roofPitch->setSuffix(QStringLiteral("°"));
    m_roofPitch->setToolTip(tr("Roof pitch"));
    auto* roofBox = new QWidget(bar);
    auto* roofRow = new QHBoxLayout(roofBox);
    roofRow->setContentsMargins(0, 0, 0, 0);
    roofRow->addWidget(m_roofKind);
    roofRow->addWidget(m_roofPitch);
    bar->addField(roofBox);
    roofBox->setVisible(false);
    // D110: a section or elevation marker is a line, a bent polyline or an arc.
    m_sectionShape = new QComboBox(bar);
    m_sectionShape->setObjectName(QStringLiteral("sectionShape"));
    m_sectionShape->addItem(tr("Line"), QStringLiteral("line"));
    m_sectionShape->addItem(tr("Polyline"), QStringLiteral("polyline"));
    m_sectionShape->addItem(tr("Curve"), QStringLiteral("curve"));
    m_sectionShape->setToolTip(tr("Marker shape: line, bent polyline (Enter finishes it) or arc"));
    auto* sectionBox = new QWidget(bar);
    auto* sectionRow = new QHBoxLayout(sectionBox);
    sectionRow->setContentsMargins(0, 0, 0, 0);
    sectionRow->addWidget(m_sectionShape);
    bar->addField(sectionBox);
    sectionBox->setVisible(false);
    // D173: interior elevations: a section or elevation with a limited depth.
    auto* depthBox = new QWidget(bar);
    auto* depthRow = new QHBoxLayout(depthBox);
    depthRow->setContentsMargins(0, 0, 0, 0);
    m_drawingDepthMode = new QComboBox(depthBox);
    m_drawingDepthMode->setObjectName(QStringLiteral("drawingDepthMode"));
    m_drawingDepthMode->addItem(tr("Infinite depth"), QStringLiteral("-1"));
    m_drawingDepthMode->addItem(tr("Cut only"), QStringLiteral("0"));
    m_drawingDepthMode->addItem(tr("Limited depth"), QStringLiteral("1"));
    m_drawingDepthMode->setToolTip(tr("How far the section or elevation sees: infinite, the cut only, or a limited depth (an interior elevation)"));
    m_drawingDepth = new LengthSpinBox(depthBox);
    m_drawingDepth->setObjectName(QStringLiteral("drawingDepth"));
    m_drawingDepth->setRange(0.1, 100.0);
    m_drawingDepth->setValue(6.0);
    m_drawingDepth->setEnabled(false);
    m_drawingDepth->setToolTip(tr("The limited depth"));
    connect(m_drawingDepthMode, &QComboBox::currentIndexChanged, m_drawingDepth, [this] {
        m_drawingDepth->setEnabled(m_drawingDepthMode->currentData().toString() == QLatin1String("1"));
    });
    depthRow->addWidget(m_drawingDepthMode);
    depthRow->addWidget(m_drawingDepth);
    bar->addField(depthBox);
    depthBox->setVisible(false);
    m_detailScale = new QSpinBox(bar);
    m_detailScale->setObjectName(QStringLiteral("detailScale"));
    m_detailScale->setRange(1, 500);
    m_detailScale->setValue(20);
    m_detailScale->setPrefix(QStringLiteral("1:"));
    m_detailScale->setToolTip(tr("Detail scale (1:n)"));
    bar->addField(m_detailScale);
    m_detailScale->setVisible(false);
    connect(m_sectionShape, &QComboBox::currentIndexChanged, this, [this] {
        m_annotationPoints.clear();
        m_sectionBulges.clear();
        m_sectionPathDone = false;
        if (m_tool == Tool::Section || m_tool == Tool::Elevation)
            m_status->showMessage(m_tool == Tool::Section ? tr("Section: click where the section line starts")
                                                          : tr("Elevation: click where the elevation line starts"));
    });
    m_lengthInput = new QLineEdit(bar);
    m_lengthInput->setObjectName(QStringLiteral("lengthInput"));
    m_lengthInput->setPlaceholderText(tr("Length"));
    m_lengthInput->setToolTip(tr("Type a length and Enter: 3.6, 3600mm, 12'6\", or a sum such as 2.4+0.15"));
    m_lengthInput->setMaximumWidth(110);
    bar->addField(m_lengthInput);
    m_measureCopy = new QToolButton(bar);
    m_measureCopy->setObjectName(QStringLiteral("measureCopy"));
    m_measureCopy->setText(tr("Copy"));
    m_measureCopy->setToolTip(tr("Copy the measurement to the clipboard"));
    bar->addField(m_measureCopy);
    connect(m_measureCopy, &QToolButton::clicked, this, [this] { m_measure->copyToClipboard(); });
    setupModifyTools(bar); // D80
    setupDraftTools(bar);  // D84
    setupDrawingDraft();   // D393
    setupMarkupTools(bar); // D87
    setupLibrary(model);   // D86
    setupStairTools(bar);  // D88
    m_hosts.value(QStringLiteral("3d"))->adoptChrome(m_toolOptions, nullptr);
    connect(m_lengthInput, &QLineEdit::returnPressed, this, [this] {
        // Sums, units and feet-inches too ("3.6/2", "3600mm", "12'6\""), in the typed unit.
        const double typedMetres = m_prefs.typedLengthUnit() == QLatin1String("project")
            ? unitToMetres(m_settings.value("length_unit").toString(QStringLiteral("m"))) : 1.0;
        const std::optional<double> parsed = units::evaluate(m_lengthInput->text(), typedMetres);
        bool ok = parsed.has_value();
        double value = parsed.value_or(0.0);
        bool typed = false;
        if (isDraftTool(m_tool)) { // D84: lengths, length<angle, radii, width;height
            DrawingView* drawing = draftingView(); // D393
            if ((drawing ? m_viewDraft : m_draftTool)->typeInput(m_lengthInput->text()))
                m_lengthInput->clear();
            if (drawing) {
                drawing->setFocus();
                return;
            }
            m_viewport->setFocus();
            return;
        }
        const QString unit = m_settings.value("length_unit").toString(QStringLiteral("m"));
        const double intoMetres = unitToMetres(unit);
        const double metres = m_prefs.typedLengthUnit() == QLatin1String("project")
            ? value * intoMetres  // D92: the field takes the project's unit
            : value;
        if (m_tool == Tool::Wall)
            typed = m_wallTool->typeLength(metres);
        else if (ok && m_tool == Tool::Rotate)
            typed = m_rotateTool->typeAngle(value); // degrees
        else if (ok && m_tool == Tool::Object) {
            setObjectAngle(value); // D86: degrees
            typed = true;
        }
        else if (ok && m_tool == Tool::Stretch)
            typed = m_gripTool->typeLength(metres);
        else if (ok)
            typed = m_twoPointTool->typeLength(metres);
        if (ok && typed)
            m_lengthInput->clear();
        m_viewport->setFocus();
    });
    setTool(Tool::None);

    onEachView([this](Viewport* v) { connect(v, &Viewport::workPointMoved, this, [this, v](QPointF p, double tolerance, Qt::KeyboardModifiers mods) {
        const bool ortho = bool(mods & Qt::ShiftModifier) != m_orthoLock; // F8 locks ortho; Shift then frees it
        switch (m_tool) {
        case Tool::Wall:
            m_wallTool->setTolerance(tolerance);
            m_wallTool->setOrtho(ortho);
            showSnap(m_wallTool->move(p));
            break;
        case Tool::Slab:
        case Tool::Roof:
        case Tool::Detail:
            m_polygonTool->setTolerance(tolerance);
            m_polygonTool->setOrtho(ortho);
            m_polygonTool->move(p);
            break;
        case Tool::Door:
        case Tool::Window:
            m_hostTool->setTolerance(tolerance);
            m_hostTool->move(p);
            break;
        case Tool::Railing:
            stairPointer(p, tolerance, mods, false); // D88
            break;
        case Tool::Stair:
            if (stairPointer(p, tolerance, mods, false)) // D88: a stair by sketch
                break;
            [[fallthrough]];
        case Tool::Beam:
        case Tool::CurtainWall:
        case Tool::Grid:
            m_twoPointTool->setTolerance(tolerance);
            m_twoPointTool->setOrtho(ortho);
            showSnap(m_twoPointTool->move(p));
            break;
        case Tool::SlabOpening:
            m_polygonTool->setTolerance(tolerance);
            m_polygonTool->setOrtho(ortho);
            m_polygonTool->move(p);
            break;
        case Tool::Column:
            m_twoPointTool->setTolerance(tolerance);
            m_columnHover = m_twoPointTool->snapper().snap(p, tolerance).point;
            updateToolPreview();
            break;
        case Tool::PlaceModel:
        case Tool::Text:
        case Tool::Dimension:
        case Tool::Mark:
        case Tool::Leader:
        case Tool::Room:
        case Tool::Mirror:
        case Tool::Section:
        case Tool::Elevation:
            m_twoPointTool->setTolerance(tolerance);
            break;
        case Tool::Move:
            m_twoPointTool->setTolerance(tolerance);
            m_twoPointTool->setOrtho(ortho);
            m_twoPointTool->move(p);
            break;
        case Tool::Rotate:
            m_rotateTool->setTolerance(tolerance);
            m_rotateTool->setOrtho(ortho);
            m_rotateTool->move(p);
            break;
        case Tool::Stretch:
            if (draftGripActive()) { // D84: the drafting point follows the mouse
                QVector<QPointF> pts = m_gripPoints;
                const QPointF from = m_gripPoints[(m_gripIndex + 1) % m_gripPoints.size()];
                pts[m_gripIndex] = m_draftTool->snapper().snap(p, tolerance, &from, ortho).point;
                QVector<Viewport::PreviewBox> boxes;
                for (int i = 0; i + 1 < pts.size(); ++i)
                    boxes.push_back({pts[i], pts[i + 1], 0.02, m_levels->activeElevation(), m_levels->activeElevation() + 0.02});
                m_viewport->setPreviewBoxes(boxes);
                break;
            }
            m_gripTool->setTolerance(tolerance);
            m_gripTool->setOrtho(ortho);
            m_gripTool->move(p);
            break;
        case Tool::Measure:
            m_measure->pointer(v, p, m_levels->activeElevation(), tolerance, ortho, false);
            break;
        case Tool::Split:
        case Tool::Trim:
        case Tool::Join:
            m_modifyTool->setTolerance(tolerance);
            m_modifyTool->move(p);
            break;
        case Tool::Line:
        case Tool::Polyline:
        case Tool::ArcCircle:
        case Tool::Rectangle:
        case Tool::Fill:
        case Tool::Cloud:
        case Tool::Area:
        case Tool::RoomSeparator:
            draftPointer(p, tolerance, mods, false);
            break;
        case Tool::Tag:
        case Tool::NorthArrow:
        case Tool::ScaleBar:
        case Tool::AngleDimension:
        case Tool::RadialDimension:
        case Tool::LevelDimension:
            markupPointer(p, tolerance, false);
            break;
        case Tool::Object:
            m_twoPointTool->setTolerance(tolerance);
            m_objectHover = m_twoPointTool->snapper().snap(p, tolerance).point;
            updateToolPreview();
            break;
        case Tool::None:
            break;
        }
    }); });
    onEachView([this](Viewport* v) { connect(v, &Viewport::workPointClicked, this, [this, v](QPointF p, double tolerance, Qt::KeyboardModifiers mods) {
        if (m_cutTool != CutTool::None) { // D95: a cut line's two points and its kept side
            cutPlaneClick(p);
            return;
        }
        const bool ortho = bool(mods & Qt::ShiftModifier) != m_orthoLock; // F8 locks ortho; Shift then frees it
        switch (m_tool) {
        case Tool::Wall:
            m_wallTool->setTolerance(tolerance);
            m_wallTool->setOrtho(ortho);
            m_wallTool->click(p);
            break;
        case Tool::Slab:
        case Tool::Roof:
        case Tool::Detail:
            m_polygonTool->setTolerance(tolerance);
            m_polygonTool->setOrtho(ortho);
            m_polygonTool->click(p);
            break;
        case Tool::Door:
        case Tool::Window:
            m_hostTool->setTolerance(tolerance);
            m_hostTool->click(p);
            break;
        case Tool::Railing:
            stairPointer(p, tolerance, mods, true); // D88
            break;
        case Tool::Stair:
            if (stairPointer(p, tolerance, mods, true)) // D88: a stair by sketch
                break;
            [[fallthrough]];
        case Tool::Beam:
        case Tool::CurtainWall:
        case Tool::Grid:
            m_twoPointTool->setTolerance(tolerance);
            m_twoPointTool->setOrtho(ortho);
            m_twoPointTool->click(p);
            break;
        case Tool::SlabOpening:
            m_polygonTool->setTolerance(tolerance);
            m_polygonTool->setOrtho(ortho);
            m_polygonTool->click(p);
            break;
        case Tool::Column:
            m_twoPointTool->setTolerance(tolerance);
            columnAt(p, ortho);
            break;
        case Tool::Room:
            roomAt(p);
            break;
        case Tool::PlaceModel:
            m_twoPointTool->setTolerance(tolerance);
            placeModelAt(m_twoPointTool->snapper().snap(p, tolerance).point, ortho);
            break;
        case Tool::Text:
        case Tool::Dimension:
        case Tool::Mark:
        case Tool::Leader:
            m_twoPointTool->setTolerance(tolerance);
            annotationClick(m_twoPointTool->snapper().snap(p, tolerance).point, mods);
            break;
        case Tool::Section:
        case Tool::Elevation:
            m_twoPointTool->setTolerance(tolerance);
            drawingClick(m_twoPointTool->snapper().snap(p, tolerance).point, mods);
            break;
        case Tool::Mirror: {
            m_twoPointTool->setTolerance(tolerance);
            m_annotationPoints << m_twoPointTool->snapper().snap(p, tolerance).point;
            if (m_annotationPoints.size() == 1) {
                m_status->showMessage(tr("Mirror: click the second point of the mirror line (Ctrl: mirror a copy)"));
            } else {
                const QVector<QPointF> pts = m_annotationPoints;
                m_annotationPoints.clear();
                mirrorSelection(pts[0], pts[1], mods & Qt::ControlModifier);
                setTool(Tool::None);
            }
            break;
        }
        case Tool::Move:
            m_detach = mods & Qt::ControlModifier;
            m_twoPointTool->setTolerance(tolerance);
            m_twoPointTool->setOrtho(ortho);
            m_twoPointTool->click(p);
            break;
        case Tool::Rotate:
            m_detach = mods & Qt::ControlModifier;
            m_rotateTool->setTolerance(tolerance);
            m_rotateTool->setOrtho(ortho);
            m_rotateTool->click(p);
            break;
        case Tool::Stretch:
            if (!m_gripTool->isDragging() && draftGripClick(p, tolerance, ortho, mods & Qt::ControlModifier,
                                                            mods & Qt::AltModifier))
                break; // D84: a drafting shape's point
            m_gripTool->setTolerance(tolerance);
            m_gripTool->setOrtho(ortho);
            m_gripTool->click(p);
            break;
        case Tool::Measure:
            m_measure->pointer(v, p, m_levels->activeElevation(), tolerance, ortho, true);
            break;
        case Tool::Split:
        case Tool::Trim:
        case Tool::Join:
            m_modifyTool->setTolerance(tolerance);
            m_modifyTool->click(p, mods);
            break;
        case Tool::Line:
        case Tool::Polyline:
        case Tool::ArcCircle:
        case Tool::Rectangle:
        case Tool::Fill:
        case Tool::Cloud:
        case Tool::Area:
        case Tool::RoomSeparator:
            draftPointer(p, tolerance, mods, true);
            break;
        case Tool::Tag:
        case Tool::NorthArrow:
        case Tool::ScaleBar:
        case Tool::AngleDimension:
        case Tool::RadialDimension:
        case Tool::LevelDimension:
            markupPointer(p, tolerance, true);
            break;
        case Tool::Object:
            m_twoPointTool->setTolerance(tolerance);
            placeObjectAt(m_twoPointTool->snapper().snap(p, tolerance).point, ortho);
            break;
        case Tool::None:
            break;
        }
    }); });
    // D100: while placing an object, a right click opens the quick switcher (its versions, Settings...).
    onEachView([this](Viewport* v) { connect(v, &Viewport::drawingContextRequested, this, [this](const QPoint& at) {
        if (m_tool != Tool::Object)
            return;
        auto* menu = new QMenu(this);
        menu->setObjectName(QStringLiteral("objectVersionMenu"));
        menu->setAttribute(Qt::WA_DeleteOnClose);
        fillObjectVersionMenu(menu);
        if (menu->isEmpty()) { // no object picked yet
            delete menu;
            setTool(Tool::None);
            return;
        }
        menu->popup(at);
    }); });
    onEachView([this](Viewport* v) { connect(v, &Viewport::drawingEnded, this, [this] {
        // Esc / right click: stop the current shape, or leave the tool when nothing is in progress.
        if (m_cutTool != CutTool::None) {
            endCutTool();
            return;
        }
        if (m_tool == Tool::Wall && m_wallTool->isDrawing())
            m_wallTool->finish();
        else if ((m_tool == Tool::Slab || m_tool == Tool::SlabOpening || m_tool == Tool::Roof
                     || m_tool == Tool::Detail) && m_polygonTool->isDrawing())
            m_polygonTool->cancel();
        else if ((m_tool == Tool::Beam || m_tool == Tool::CurtainWall || m_tool == Tool::Grid || m_tool == Tool::Move || m_tool == Tool::Stair)
            && m_twoPointTool->isDrawing())
            m_twoPointTool->cancel();
        else if (isDraftTool(m_tool) && m_draftTool->isDrawing())
            m_draftTool->escape(); // D84: a polyline ends open, anything else is dropped
        else if ((m_tool == Tool::Stair || m_tool == Tool::Railing) && m_pathTool->isDrawing())
            m_pathTool->escape(); // D88: a walking line or a path of two points or more is used
        else if (m_tool == Tool::Rotate && m_rotateTool->stage() > 0)
            m_rotateTool->cancel();
        else if (m_tool == Tool::Stretch && draftGripActive()) {
            m_gripIndex = -1;
            m_viewport->setPreviewBoxes({});
        } else if (m_tool == Tool::Stretch && m_gripTool->isDragging())
            m_gripTool->cancel();
        else if (isMarkupTool(m_tool) && (!m_annotationPoints.isEmpty() || !m_tagElement.isEmpty())) {
            m_annotationPoints.clear(); // D87: start the dimension or tag again
            m_tagElement.clear();
            updateMarkupPreview();
            startMarkupTool(m_tool);
        } else if (m_tool == Tool::Measure && m_measure->tool()->isMeasuring())
            m_measure->clear(); // D79: Esc clears the measurement; again leaves the tool
        else if ((m_tool == Tool::Trim || m_tool == Tool::Join) && m_modifyTool->stage() > 0) {
            m_modifyTool->cancel(); // a new boundary / first element
            m_status->showMessage(m_modifyTool->hint());
        }
        else
            setTool(Tool::None);
    }); });
    onEachView([this](Viewport* v) { connect(v, &Viewport::drawingConfirmed, this, [this] {
        if (m_tool == Tool::Wall)
            m_wallTool->finish();
        else if (m_tool == Tool::Slab || m_tool == Tool::SlabOpening || m_tool == Tool::Roof
            || m_tool == Tool::Detail)
            m_polygonTool->finish();
        else if (m_tool == Tool::Measure)
            m_measure->finish();
        else if (isDraftTool(m_tool))
            m_draftTool->finish();
        else if (m_tool == Tool::Stair || m_tool == Tool::Railing)
            m_pathTool->finish(); // D88
        else if ((m_tool == Tool::Section || m_tool == Tool::Elevation) && m_annotationPoints.size() >= 2) {
            m_sectionPathDone = true;
            m_status->showMessage(tr("Click the side the drawing looks at"));
        }
    }); });
    onEachView([this](Viewport* v) { connect(v, &Viewport::lengthKeyTyped, this, [this](const QString& text) {
        if (m_lengthInput->isHidden() || m_toolOptions->isHidden())
            return;
        m_lengthInput->setFocus();
        m_lengthInput->insert(text);
    }); });
    connect(m_wallTool, &WallTool::previewChanged, this, &MainWindow::updateToolPreview);
    connect(m_polygonTool, &PolygonTool::previewChanged, this, &MainWindow::updateToolPreview);
    connect(m_hostTool, &HostTool::previewChanged, this, &MainWindow::updateToolPreview);
    connect(m_twoPointTool, &TwoPointTool::previewChanged, this, &MainWindow::updateToolPreview);
    connect(m_twoPointTool, &TwoPointTool::segmentFinished, this, [this](QPointF a, QPointF b) {
        if (m_tool == Tool::Move)
            moveSelection(b - a, m_detach);
        else if (m_tool == Tool::Stair)
            createStair(a, b);
        else
            createSegment(a, b);
    });
    connect(m_rotateTool, &RotateTool::previewChanged, this, &MainWindow::updateToolPreview);
    connect(m_gripTool, &GripTool::previewChanged, this, &MainWindow::updateToolPreview);
    connect(m_rotateTool, &RotateTool::rotationFinished, this, [this](QPointF c, double a) { rotateSelection(c, a, m_detach); });
    connect(m_gripTool, &GripTool::stretchRequested, this, &MainWindow::stretchWall);
    connect(m_wallTool, &WallTool::wallRequested, this, &MainWindow::createWall);
    connect(m_polygonTool, &PolygonTool::polygonFinished, this, [this](const QVector<QPointF>& outline) {
        if (m_tool == Tool::SlabOpening)
            addSlabOpening(outline);
        else if (m_tool == Tool::Roof)
            createRoof(outline);
        else if (m_tool == Tool::Detail)
            createDetail(outline);
        else
            createSlab(outline);
    });
    connect(m_polygonTool, &PolygonTool::rejected, this, [this](const QString& why) { m_status->showMessage(why); });
    connect(m_hostTool, &HostTool::openingRequested, this, &MainWindow::insertOpening);
    setupInputAids(); // D89: tracker, guides (after the tool dispatch above: it reads what the tools snapped)
}

QJsonObject MainWindow::currentType() const
{
    return m_types->currentData().toJsonObject();
}

void MainWindow::refreshTypes()
{
    const char* source = nullptr;
    QStringList args;
    switch (m_tool) {
    case Tool::Wall:
        source = "wall_types";
        break;
    case Tool::Slab:
        source = "slab_types";
        break;
    case Tool::Door:
        source = "opening_types";
        args << QStringLiteral("door");
        break;
    case Tool::Window:
        source = "opening_types";
        args << QStringLiteral("window");
        break;
    case Tool::Column:
        source = "column_types";
        break;
    case Tool::Beam:
        source = "beam_types";
        break;
    case Tool::PlaceModel:
        source = "models";
        break;
    case Tool::Text:
    case Tool::Dimension:
    case Tool::Mark:
    case Tool::Leader:
    case Tool::Room:
    case Tool::Mirror:
    case Tool::Section:
    case Tool::Elevation:
        break;
    case Tool::Grid:
    case Tool::Measure:
    case Tool::Railing:
        break;
    case Tool::Split:
    case Tool::Trim:
    case Tool::Join:
    case Tool::Line:
    case Tool::Polyline:
    case Tool::ArcCircle:
    case Tool::Rectangle:
    case Tool::Fill:
    case Tool::Tag:
    case Tool::NorthArrow:
    case Tool::ScaleBar:
    case Tool::Cloud:
    case Tool::AngleDimension:
    case Tool::RadialDimension:
    case Tool::LevelDimension:
    case Tool::Object:
    case Tool::Area:
    case Tool::RoomSeparator:
    case Tool::None:
        break;
    }
    const QString current = currentType().value("guid").toString();
    const QSignalBlocker block(m_types);
    m_types->clear();
    if (!source)
        return;
    const QJsonObject listing = bridge(source, args);
    for (const auto& t : listing.value(listing.contains("models") ? "models" : "types").toArray()) {
        const QJsonObject o = t.toObject();
        m_types->addItem(o.value("name").toString(), o);
        if (o.value("guid").toString() == current)
            m_types->setCurrentIndex(m_types->count() - 1);
    }
    m_hostTool->setWidth(currentType().value("width").toDouble(0.9));
}

void MainWindow::refreshSnapData()
{
    if (!m_levels)
        return;
    const QString storey = m_levels->activeStorey();
    // A face sketch uses plane coordinates; the plan snap data is in world x/y, so object snaps are off.
    for (const QJsonValue& v : bridge("sketches").value("sketches").toArray()) {
        const QJsonObject s = v.toObject();
        if (s.value("guid").toString() != storey)
            continue;
        const QJsonArray normal = s.value("plane").toObject().value("normal").toArray();
        if (normal.size() == 3 && std::abs(normal.at(2).toDouble()) < 0.99) {
            applySnapData(QJsonObject{}, ++m_snapToken);
            return;
        }
        break;
    }
    const QString mesh = m_prefs.meshVertexSnaps() ? QStringLiteral("1") : QStringLiteral("0"); // D92
    const quint64 token = ++m_snapToken;
    m_snapWanted = token;
    // Small models fit in a synchronous call (and a tool must have its walls and grid at once).
    // Large models get the data in the background; the view stays responsive while it computes.
    if (m_loadedElements <= 10'000) {
        applySnapData(bridge("snap_data", {storey, mesh}), token);
        return;
    }
    if (m_snapPending)
        return; // the running worker starts the newest request when it finishes
    startSnapRequest(token, storey, mesh);
}

void MainWindow::startSnapRequest(quint64 token, const QString& storey, const QString& mesh)
{
    m_snapPending = true;
    runBridgeAsync([storey, mesh] {
        return PythonEngine::instance().callJson("snap_data", {storey, mesh}, nullptr).object();
    }, [this, token](const QJsonObject& data) {
        m_snapPending = false;
        if (token == m_snapToken)
            applySnapData(data, token);
        if (m_snapWanted != token)
            refreshSnapData(); // a newer edit or level asked while this one ran
    });
}

void MainWindow::applySnapData(const QJsonObject& data, quint64)
{
    const QVector<SnapWall> walls = Snapper::parse(data);
    const QVector<SnapLine> lines = Snapper::parseGrid(data);
    const QVector<SnapPoint> points = Snapper::parsePoints(data); // D84: drafting shapes' points
    const QVector<SnapCircle> circles = Snapper::parseCircles(data); // D188: tangent snapping
    for (Snapper* s : {&m_wallTool->snapper(), &m_polygonTool->snapper(), &m_twoPointTool->snapper(),
             &m_rotateTool->snapper(), &m_gripTool->snapper(), &m_measure->tool()->snapper(), &m_modifyTool->snapper(),
             &m_draftTool->snapper()}) {
        s->setWalls(walls);
        s->setGridLines(lines);
        s->setPoints(points);
        s->setCircles(circles);
    }
    if (m_tool == Tool::Split || m_tool == Tool::Trim || m_tool == Tool::Join) // D80: beams too
        m_modifyTool->setTargets(data, bridge("modify_targets", {m_levels->activeStorey()}));
    m_hostTool->setWalls(walls);
    QVector<Viewport::GridLine> shown;
    for (const SnapLine& l : lines)
        shown.push_back({l.a, l.b, l.tag});
    m_viewport->setGridLines(shown, m_levels->activeElevation());
    refreshUnderlays(); // D85: and their snap points
    refreshConstructionGrid(); // D98: its height follows the level, its extent the model
}

void MainWindow::updateToolPreview()
{
    const double z = m_levels ? m_levels->activeElevation() : 0.0;
    const QJsonObject type = currentType();
    QVector<Viewport::PreviewBox> boxes;
    switch (m_tool) {
    case Tool::Wall: {
        m_viewport->setWallPreview(m_wallTool->preview(), type.value("thickness").toDouble(), m_wallHeight->value(),
            type.value("centres").toObject().value(wallReference()).toDouble(0.0));
        const QVector<QPointF> arc = m_wallTool->arcPreview(); // D97: a curved wall, as short pieces
        const double t = std::max(type.value("thickness").toDouble(), 0.05);
        for (int i = 0; i + 1 < arc.size(); ++i)
            boxes.push_back({arc[i], arc[i + 1], t, z, z + m_wallHeight->value()});
        m_viewport->setPreviewBoxes(boxes);
        return;
    }
    case Tool::Stair:
    case Tool::Railing:
        updateStairPreview(); // D88 (StairTools.cpp)
        return;
    case Tool::SlabOpening:
    case Tool::Roof:
    case Tool::Detail:
    case Tool::Slab: {
        // The outline as thin walls of the slab's depth, its top at the level.
        QVector<QPointF> pts = m_polygonTool->points();
        if (const auto hover = m_polygonTool->hover(); hover && !pts.isEmpty())
            pts << *hover;
        const double depth = std::max(type.value("thickness").toDouble(), 0.05);
        for (int i = 0; i + 1 < pts.size(); ++i)
            boxes.push_back({pts[i], pts[i + 1], 0.05, z - depth, z});
        break;
    }
    case Tool::Column:
        if (m_columnHover) {
            const double w = type.value("width").toDouble(0.3), d = type.value("depth").toDouble(0.3);
            boxes.push_back({*m_columnHover - QPointF(w / 2, 0), *m_columnHover + QPointF(w / 2, 0), d, z, z + m_wallHeight->value()});
        }
        break;
    case Tool::Beam:
        if (const auto seg = m_twoPointTool->preview()) {
            const double top = z + m_wallHeight->value();
            boxes.push_back({seg->first, seg->second, type.value("width").toDouble(0.2), top - type.value("depth").toDouble(0.4), top});
        }
        break;
    case Tool::Grid:
    case Tool::Move:
        if (const auto seg = m_twoPointTool->preview())
            boxes.push_back({seg->first, seg->second, 0.03, z, z + 0.02});
        break;
    case Tool::Rotate:
        if (const auto c = m_rotateTool->centre()) {
            if (const auto r = m_rotateTool->reference())
                boxes.push_back({*c, *r, 0.03, z, z + 0.02});
            if (const auto h = m_rotateTool->hover())
                boxes.push_back({*c, *h, 0.03, z, z + 0.02});
        }
        break;
    case Tool::Stretch:
        if (const auto axis = m_gripTool->preview())
            boxes.push_back({axis->first, axis->second, std::max(m_gripTool->thickness(), 0.05), z, z + m_wallHeight->value()});
        break;
    case Tool::Door:
    case Tool::Window:
        if (const auto host = m_hostTool->hover()) {
            const double w = type.value("width").toDouble(0.9);
            const QPointF u(std::cos(host->angle), std::sin(host->angle));
            const double sill = type.value("sill").toDouble();
            boxes.push_back({host->centre - u * (w / 2), host->centre + u * (w / 2), host->thickness + 0.06,
                z + sill, z + sill + type.value("height").toDouble(2.1)});
        }
        break;
    case Tool::Measure: // draws its own path (MeasureController)
        break;
    case Tool::Split:
    case Tool::Trim:
    case Tool::Join:
        updateModifyPreview();
        return;
    case Tool::Line:
    case Tool::Polyline:
    case Tool::ArcCircle:
    case Tool::Rectangle:
    case Tool::Fill:
    case Tool::Cloud:
    case Tool::Area:
    case Tool::RoomSeparator:
        updateDraftPreview();
        return;
    case Tool::Tag:
    case Tool::NorthArrow:
    case Tool::ScaleBar:
    case Tool::AngleDimension:
    case Tool::RadialDimension:
    case Tool::LevelDimension:
        updateMarkupPreview();
        return;
    case Tool::Object:
        updateObjectPreview();
        return;
    case Tool::None:
        break;
    }
    m_viewport->setPreviewBoxes(boxes);
}

void MainWindow::showSnap(const Snap& snap)
{
    static const char* const names[] = {"", QT_TR_NOOP("endpoint"), QT_TR_NOOP("midpoint"), QT_TR_NOOP("perpendicular"),
        QT_TR_NOOP("on wall"), QT_TR_NOOP("angle"), QT_TR_NOOP("grid"), QT_TR_NOOP("grid crossing"), QT_TR_NOOP("on grid line"),
        QT_TR_NOOP("wall face end"), QT_TR_NOOP("on wall face"), QT_TR_NOOP("centre"), QT_TR_NOOP("underlay endpoint"),
        QT_TR_NOOP("underlay midpoint"), QT_TR_NOOP("underlay crossing"), QT_TR_NOOP("on underlay line"),
        QT_TR_NOOP("intersection"), QT_TR_NOOP("guide crossing"), QT_TR_NOOP("on guide"), QT_TR_NOOP("parallel"),
        QT_TR_NOOP("tracker"), QT_TR_NOOP("typed")}; // D89
    QString text = tr("Wall: click the next point, type a length, Esc to finish");
    const auto preview = m_tool == Tool::Wall ? m_wallTool->preview() : m_twoPointTool->preview();
    if (preview) {
        const QPointF d = preview->second - preview->first;
        text = tr("Length %1").arg(formatLength(std::hypot(d.x(), d.y())));
    }
    if (snap.kind != Snap::None)
        text += QStringLiteral("  ·  ") + tr(names[snap.kind]);
    m_status->showMessage(text);
}

void MainWindow::setTool(Tool tool)
{
    if (m_cutTool != CutTool::None) { // D95: choosing a tool leaves the cut-plane tool
        m_cutTool = CutTool::None;
        m_cutPoints.clear();
        if (m_viewport)
            m_viewport->setFacePickMode(false);
    }
    // However setTool ends, the options strip shows only while a tool is active (D71).
    struct ShowOptions {
        MainWindow* w;
        ~ShowOptions() { w->m_toolOptions->setActive(w->m_tool != Tool::None); }
    } showOptions{this};
    if (m_inputAids)
        m_inputAids->reset(); // D89: typed values and guides belong to the tool
    if (tool != Tool::None && m_levels->activeStorey().isEmpty()) {
        showError(tr("Cannot model"), tr("The model has no level. Add a level first."));
        tool = Tool::None;
    }
    m_wallTool->finish();
    m_polygonTool->cancel();
    m_twoPointTool->cancel();
    m_draftTool->cancel();
    m_rotateTool->cancel();
    m_gripTool->cancel();
    m_measure->stop();
    m_columnHover.reset();
    m_objectHover.reset();
    m_annotationPoints.clear();
    m_tool = tool;
    m_viewDraft->cancel(); // D393
    m_viewPoints.clear();
    m_viewBoundary.reset(); // D401
    m_viewOffset.clear();
    for (DrawingView* view : std::as_const(m_drawingViews))
        view->setDrawingMode(false);
    if (m_viewport)
        m_viewport->setRightClickMenu(tool == Tool::Object); // D100: the quick switcher, not the end
    m_measureCopy->setVisible(tool == Tool::Measure);
    { StepTimer _(m_timings, "tool:modify"); startModifyTool(tool); } // D80: its mode list in the options bar
    { StepTimer _(m_timings, "tool:draft"); startDraftTool(tool); }  // D84: line type, arc mode, fill pattern
    { StepTimer _(m_timings, "tool:stair"); startStairTool(tool); }  // D88: stair or ramp, shape, sizes; railing mode
    { StepTimer _(m_timings, "tool:markup"); startMarkupTool(tool); } // D87: tag style, shape, leader; radius/diameter, level/spot; revision
    m_twoPointTool->snapper().setFaceSnapping(tool == Tool::Dimension); // dimensions measure wall faces
    for (auto it = m_toolActions.constBegin(); it != m_toolActions.constEnd(); ++it) {
        const QSignalBlocker block(it.value());
        it.value()->setChecked(it.key() == int(tool));
    }
    m_wallHeight->setVisible(tool == Tool::Wall || tool == Tool::Column || tool == Tool::Beam || tool == Tool::Roof || tool == Tool::CurtainWall);
    const bool member = tool == Tool::Column || tool == Tool::Beam;
    m_memberLeanX->setVisible(tool == Tool::Column);
    m_memberLeanY->setVisible(tool == Tool::Column);
    m_memberTaper->setVisible(member);
    m_memberSegments->setVisible(member);
    m_memberTop2->setVisible(tool == Tool::Beam);
    m_slabSlopeX->setVisible(tool == Tool::Slab);
    m_slabSlopeY->setVisible(tool == Tool::Slab);
    m_slabEdge->setVisible(tool == Tool::Slab);
    m_wallReference->setVisible(tool == Tool::Wall);
    m_wallGeometry->setVisible(tool == Tool::Wall);
    m_objectGravity->setVisible(tool == Tool::Object);
    m_objectFit->setVisible(tool == Tool::Object);
    m_objectVersionCombo->setVisible(tool == Tool::Object);
    m_favourites->setVisible(!favouriteTool(tool).isEmpty());
    if (tool == Tool::Wall) {
        const int i = m_wallReference->findData(m_settings.value("wall_reference_line").toString(QStringLiteral("Outside face")));
        m_wallReference->setCurrentIndex(std::max(0, i));
    }
    m_wallHeight->setToolTip(tool == Tool::Roof ? tr("Eaves height above the level") : tr("Wall height"));
    m_roofKind->parentWidget()->setVisible(tool == Tool::Roof);
    m_sectionShape->parentWidget()->setVisible(tool == Tool::Section || tool == Tool::Elevation);
    m_drawingDepthMode->parentWidget()->setVisible(tool == Tool::Section || tool == Tool::Elevation);
    if (m_detailScale)
        m_detailScale->setVisible(tool == Tool::Detail);
    m_lengthInput->setVisible(tool == Tool::Wall || tool == Tool::Beam || tool == Tool::Grid || tool == Tool::Move
        || tool == Tool::Rotate || tool == Tool::Stretch || isDraftTool(tool) || tool == Tool::Object);
    const QString unit = m_settings.value("length_unit").toString(QStringLiteral("m"));
    m_lengthInput->setPlaceholderText(tool == Tool::Rotate || tool == Tool::Object ? tr("Angle (degrees)")
        : m_prefs.typedLengthUnit() == QLatin1String("project") ? tr("Length (%1)").arg(unit) : tr("Length (m)"));
    if (m_objectTurn)
        m_objectTurn->setEnabled(tool == Tool::Object); // Tab moves the focus otherwise
    const bool typed = tool == Tool::Wall || tool == Tool::Slab || tool == Tool::Door || tool == Tool::Window
        || tool == Tool::Column || tool == Tool::Beam || tool == Tool::PlaceModel;
    m_types->setVisible(typed);
    const bool needsSlab = tool == Tool::SlabOpening
        && (m_selection.size() != 1 || m_viewport->typeOf(m_selection.first()) != QLatin1String("IfcSlab"));
    if (((tool == Tool::Move || tool == Tool::Rotate) && m_selection.isEmpty()) || needsSlab) {
        m_status->showMessage(needsSlab ? tr("Select one slab first, then draw the opening")
                                           : tr("Select something first, then move or rotate it"));
        tool = Tool::None;
        m_tool = tool;
        for (auto it = m_toolActions.constBegin(); it != m_toolActions.constEnd(); ++it) {
            const QSignalBlocker block(it.value());
            it.value()->setChecked(it.key() == int(Tool::None));
        }
        m_viewport->setDrawingMode(false);
        return;
    }
    { StepTimer _(m_timings, "tool:refreshTypes"); refreshTypes(); }
    if (tool == Tool::None) {
        m_viewport->setDrawingMode(false);
        m_status->clearMessage();
        return;
    }
    if (startViewTool(tool)) { // D393: it draws on the section or elevation in the front tab
        m_viewport->setDrawingMode(false);
        return;
    }
    { StepTimer _(m_timings, "tool:snap"); refreshSnapData(); }
    { StepTimer _(m_timings, "tool:drawingMode"); m_viewport->setDrawingMode(true, workPlaneZ()); }
    m_viewport->setFocus();
    switch (tool) {
    case Tool::Wall:
        m_status->showMessage(tr("Wall: click the start point"));
        break;
    case Tool::Slab:
        m_status->showMessage(tr("Slab: click the outline's points; click the first point or press Enter to close"));
        break;
    case Tool::Column:
        m_status->showMessage(tr("Column: click to place it"));
        break;
    case Tool::Beam:
    case Tool::Grid:
        m_status->showMessage(tr("Click the first point"));
        break;
    case Tool::Move:
        m_status->showMessage(tr("Move: click a base point, then where it goes (Ctrl: detach joined walls)"));
        break;
    case Tool::Rotate:
        m_status->showMessage(tr("Rotate: click the centre, then a reference direction, then the new direction"));
        break;
    case Tool::Stretch:
        m_gripIndex = -1;
        m_gripDrawing = false;
        m_gripBulges.clear();
        m_status->showMessage(tr("Stretch: click near a wall end or a point of a line, arc, fill or section marker, then its new position"));
        break;
    case Tool::Measure:
        m_status->showMessage(m_measure->text());
        break;
    case Tool::Split:
    case Tool::Trim:
    case Tool::Join:
        m_status->showMessage(m_modifyTool->hint());
        break;
    case Tool::Line:
    case Tool::Polyline:
    case Tool::ArcCircle:
    case Tool::Rectangle:
    case Tool::Fill:
    case Tool::RoomSeparator:
        m_status->showMessage(m_draftTool->hint());
        break;
    case Tool::Area:
        m_status->showMessage(tr("Area: click its outline, or Alt+click inside walls"));
        break;
    case Tool::Cloud:
    case Tool::Tag:
    case Tool::NorthArrow:
    case Tool::ScaleBar:
    case Tool::AngleDimension:
    case Tool::RadialDimension:
    case Tool::LevelDimension:
        startMarkupTool(tool); // D87: its first step's hint
        break;
    case Tool::Object:
        refreshLibrary();
        showObjectVersion();
        m_status->showMessage(tr("Object: click where it goes (Tab: turn 90 degrees, type an angle + Enter; Shift: turned for this click)"));
        break;
    case Tool::Stair:
    case Tool::Railing:
        startStairTool(tool); // D88: its hint
        break;
    case Tool::SlabOpening:
        m_status->showMessage(tr("Slab opening: draw the hole's outline; click the first point or press Enter to close"));
        break;
    case Tool::Text:
        m_status->showMessage(tr("Text: click where the label goes"));
        break;
    case Tool::Dimension:
        m_status->showMessage(tr("Dimension: click the first point to measure"));
        break;
    case Tool::Mark:
        m_status->showMessage(tr("Mark: click what to mark"));
        break;
    case Tool::Leader:
        m_status->showMessage(tr("Leader: click what it points at"));
        break;
    case Tool::Room:
        m_status->showMessage(tr("Room: click inside the walls that enclose it"));
        break;
    case Tool::Roof:
        m_status->showMessage(tr("Roof: click the eaves outline's points; click the first point or press Enter to close"));
        break;
    case Tool::Mirror:
        m_status->showMessage(m_selection.isEmpty() ? tr("Mirror: select what to mirror first")
                                                       : tr("Mirror: click the first point of the mirror line"));
        break;
    case Tool::Section:
        m_annotationPoints.clear();
        m_sectionBulges.clear();
        m_sectionPathDone = false;
        m_status->showMessage(m_sectionShape->currentData().toString() == QLatin1String("polyline")
                ? tr("Section: click the corners; Enter finishes the line, then click the side it looks at")
                : tr("Section: click where the section line starts"));
        break;
    case Tool::Elevation:
        m_annotationPoints.clear();
        m_sectionBulges.clear();
        m_sectionPathDone = false;
        m_status->showMessage(m_sectionShape->currentData().toString() == QLatin1String("polyline")
                ? tr("Elevation: click the corners; Enter finishes the line, then click the side it looks at")
                : tr("Elevation: click where the elevation line starts"));
        break;
    case Tool::Detail:
        m_status->showMessage(tr("Detail: click the corners of the area to enlarge, then Enter"));
        break;
    case Tool::PlaceModel:
        m_status->showMessage(m_types->count() ? tr("Place model: click where its origin goes (Shift: turned 90 degrees)")
                                                  : tr("There are no models yet: use New model... next to the levels"));
        break;
    default:
        m_status->showMessage(tr("Click on a wall to place it"));
        break;
    }
}

bool MainWindow::moveSelection(QPointF delta, bool detach)
{
    if (m_selection.isEmpty())
        return false;
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    // Doors and windows on their own slide along their walls; anything else moves freely.
    bool onlyOpenings = true;
    for (const QString& g : std::as_const(m_selection)) {
        const QString type = m_viewport->typeOf(g);
        if (type != QLatin1String("IfcDoor") && type != QLatin1String("IfcWindow"))
            onlyOpenings = false;
    }
    const QJsonObject r = onlyOpenings
        ? bridge("slide_openings", {jsonList(m_selection), num(delta.x()), num(delta.y())})
        : bridge("move_elements", {jsonList(m_selection), num(delta.x()), num(delta.y()), QStringLiteral("0"),
              detach ? QStringLiteral("1") : QStringLiteral("0")});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not move: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::rotateSelection(QPointF centre, double radians, bool detach)
{
    if (m_selection.isEmpty())
        return false;
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("rotate_elements", {jsonList(m_selection), num(centre.x()), num(centre.y()), num(radians),
        detach ? QStringLiteral("1") : QStringLiteral("0")});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not rotate: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::stretchWall(const QString& wall, QPointF p1, QPointF p2)
{
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("set_wall_axis", {wall, num(p1.x()), num(p1.y()), num(p2.x()), num(p2.y())});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not stretch: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::setWallHeight(const QStringList& walls, double height)
{
    const QJsonObject r = bridge("set_wall_height", {jsonList(walls), QString::number(height, 'g', 17)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not change the height: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

QJsonObject MainWindow::openingInfo(const QString& guid)
{
    for (const auto& o : bridge("snap_data", {m_levels->activeStorey()}).value("openings").toArray())
        if (o.toObject().value("guid").toString() == guid)
            return o.toObject();
    return {};
}

bool MainWindow::resizeOpening(const QString& guid, double width, double height, double sill)
{
    const QJsonObject info = openingInfo(guid);
    if (info.isEmpty()) {
        m_status->showMessage(tr("Select one door or window on the active level"));
        return false;
    }
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("edit_opening", {guid, num(info.value("along").toDouble()), num(width), num(height), num(sill)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not resize: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

void MainWindow::wallHeightDialog()
{
    QStringList walls;
    for (const QString& g : std::as_const(m_selection))
        if (m_viewport->typeOf(g) == QLatin1String("IfcWall"))
            walls << g;
    if (walls.isEmpty()) {
        m_status->showMessage(tr("Select one or more walls first"));
        return;
    }
    bool ok = false;
    const double height = askLength(this, tr("Wall height"), tr("Height:"), m_wallHeight->value(), 0.1, 100.0, &ok);
    if (ok)
        setWallHeight(walls, height);
}

void MainWindow::openingSizeDialog()
{
    const QJsonObject info = m_selection.size() == 1 ? openingInfo(m_selection.first()) : QJsonObject();
    if (info.isEmpty()) {
        m_status->showMessage(tr("Select one door or window on the active level"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Door/window size"));
    auto* form = new QFormLayout(&dialog);
    auto spin = [&](double value) {
        auto* box = new LengthSpinBox(&dialog);
        box->setRange(0.0, 20.0);
        box->setSingleStep(0.05);
        box->setValue(value);
        return box;
    };
    QDoubleSpinBox* width = spin(info.value("width").toDouble());
    QDoubleSpinBox* height = spin(info.value("height").toDouble());
    QDoubleSpinBox* sill = spin(info.value("sill").toDouble());
    form->addRow(tr("Width:"), width);
    form->addRow(tr("Height:"), height);
    form->addRow(tr("Sill height:"), sill);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() == QDialog::Accepted)
        resizeOpening(m_selection.first(), width->value(), height->value(), sill->value());
}

void MainWindow::editWorkPlane()
{
    bool ok = false;
    const double z = askLength(this, tr("Free work plane"),
        tr("Height above project zero. Drawing and snapping use this plane instead of the active level:"),
        workPlaneZ(), -1000.0, 1000.0, &ok);
    if (!ok)
        return;
    const QJsonObject result = bridge("set_work_plane", {QString::number(z), QStringLiteral("true"),
        QString::number(workPlaneAngle()), QString::number(workPlaneTilt()),
        QString::number(workPlaneBearing())});
    if (!result.value("ok").toBool()) {
        showError(tr("Work plane"), result.value("error").toString());
        return;
    }
    applyWorkPlane();
    saveViewWorkPlane();
    m_status->showMessage(tr("Drawing at work plane %1 m").arg(z));
}

double MainWindow::workPlaneAngle()
{
    const QJsonObject plane = bridge("work_plane");
    return plane.value("ok").toBool() ? plane.value("angle").toDouble() : 0.0;
}

double MainWindow::workPlaneTilt()
{
    const QJsonObject plane = bridge("work_plane");
    return plane.value("ok").toBool() ? plane.value("tilt").toDouble() : 0.0;
}

double MainWindow::workPlaneBearing()
{
    const QJsonObject plane = bridge("work_plane");
    return plane.value("ok").toBool() ? plane.value("bearing").toDouble() : 0.0;
}

gp_Dir MainWindow::workPlaneNormal()
{
    // D219: tilt is the angle from the level (0-85 degrees); bearing is where the normal leans,
    // measured counter-clockwise from +X. At 0 the normal is straight up.
    const double tilt = workPlaneTilt() * M_PI / 180.0;
    const double bearing = workPlaneBearing() * M_PI / 180.0;
    return gp_Dir(std::sin(tilt) * std::cos(bearing), std::sin(tilt) * std::sin(bearing), std::cos(tilt));
}

void MainWindow::loadViewWorkPlane(const QString& storey)
{
    if (storey.isEmpty())
        return;
    const QJsonObject r = bridge("level_work_plane", {storey});
    if (!r.value("ok").toBool())
        return;
    const QJsonObject plane = r.value("plane").toObject();
    if (plane.isEmpty())
        return;
    const QJsonObject result = bridge("set_work_plane",
        {QString::number(plane.value("z").toDouble()),
         plane.value("enabled").toBool() ? QStringLiteral("true") : QStringLiteral("false"),
         QString::number(plane.value("angle").toDouble()),
         QString::number(plane.value("tilt").toDouble()),
         QString::number(plane.value("bearing").toDouble())});
    if (result.value("ok").toBool())
        applyWorkPlane();
}

void MainWindow::saveViewWorkPlane()
{
    const QString storey = m_levels->activeStorey();
    if (storey.isEmpty())
        return;
    const QJsonObject plane = bridge("work_plane");
    if (!plane.value("ok").toBool())
        return;
    bridge("set_level_work_plane", {storey,
        plane.value("enabled").toBool() ? QStringLiteral("true") : QStringLiteral("false"),
        QString::number(plane.value("z").toDouble()),
        QString::number(plane.value("angle").toDouble()),
        QString::number(plane.value("tilt").toDouble()),
        QString::number(plane.value("bearing").toDouble())});
}

void MainWindow::applyWorkPlane()
{
    if (!m_viewport)
        return;
    if (m_viewport->isSketchView())
        return; // W16: a sketch view keeps its plane normal, not the project work plane
    m_viewport->setWorkPlaneZ(workPlaneZ());
    m_viewport->setPlanRotation(workPlaneAngle());
    m_viewport->setWorkPlaneNormal(workPlaneNormal());
}

void MainWindow::editWorkPlaneRotation()
{
    bool ok = false;
    const double degrees = QInputDialog::getDouble(this, tr("Work plane rotation"),
        tr("Plan rotation in degrees (positive turns the plan counter-clockwise):"),
        workPlaneAngle() * 180.0 / M_PI, -180.0, 180.0, 1, &ok);
    if (!ok)
        return;
    const QJsonObject plane = bridge("work_plane");
    const QJsonObject result = bridge("set_work_plane",
        {QString::number(workPlaneZ()), plane.value("enabled").toBool() ? QStringLiteral("true")
                                                                    : QStringLiteral("false"),
            QString::number(degrees * M_PI / 180.0), QString::number(workPlaneTilt()),
            QString::number(workPlaneBearing())});
    if (!result.value("ok").toBool()) {
        showError(tr("Work plane"), result.value("error").toString());
        return;
    }
    applyWorkPlane();
    saveViewWorkPlane();
    m_status->showMessage(tr("Plan rotated %1 degrees").arg(degrees));
}

void MainWindow::editWorkPlaneTilt()
{
    // D219: one dialog for the two numbers that orient the plane; 0/0 is level.
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Work plane tilt"));
    auto* form = new QFormLayout(&dialog);
    auto* tilt = new QDoubleSpinBox(&dialog);
    tilt->setRange(0.0, 85.0);
    tilt->setDecimals(1);
    tilt->setSuffix(tr(" deg"));
    tilt->setValue(workPlaneTilt());
    tilt->setToolTip(tr("Angle from the level: 0 draws on a horizontal plane"));
    auto* bearing = new QDoubleSpinBox(&dialog);
    bearing->setRange(0.0, 360.0);
    bearing->setDecimals(1);
    bearing->setSuffix(tr(" deg"));
    bearing->setWrapping(true);
    bearing->setValue(workPlaneBearing());
    bearing->setToolTip(tr("Direction the plane's normal leans, counter-clockwise from +X"));
    auto* reset = new QPushButton(tr("Level"), &dialog);
    form->addRow(tr("Tilt:"), tilt);
    form->addRow(tr("Bearing:"), bearing);
    form->addRow(reset);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(reset, &QPushButton::clicked, &dialog, [tilt, bearing] {
        tilt->setValue(0.0);
        bearing->setValue(0.0);
    });
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject plane = bridge("work_plane");
    const QJsonObject result = bridge("set_work_plane",
        {QString::number(workPlaneZ()), QStringLiteral("true"), QString::number(workPlaneAngle()),
            QString::number(tilt->value()), QString::number(bearing->value())});
    if (!result.value("ok").toBool()) {
        showError(tr("Work plane"), result.value("error").toString());
        return;
    }
    applyWorkPlane();
    saveViewWorkPlane();
    if (tilt->value() <= 0.0)
        m_status->showMessage(tr("Work plane is level at %1 m").arg(workPlaneZ()));
    else
        m_status->showMessage(
            tr("Work plane tilted %1 degrees towards %2 degrees").arg(tilt->value()).arg(bearing->value()));
}

double MainWindow::workPlaneZ()
{
    // A free work plane overrides the active level for drawing and snapping; it is a project
    // setting, so it survives reopen and versions like the rest of the tool state.
    const QJsonObject plane = bridge("work_plane");
    if (plane.value("ok").toBool() && plane.value("enabled").toBool())
        return plane.value("z").toDouble();
    return m_levels->activeElevation();
}

double MainWindow::heightToNextLevel()
{
    const double here = m_levels->activeElevation();
    double next = 0;
    bool found = false;
    for (const auto& s : bridge("storeys").value("storeys").toArray()) {
        const double e = s.toObject().value("elevation").toDouble();
        if (e > here + 1e-6 && (!found || e < next)) {
            next = e;
            found = true;
        }
    }
    return found ? next - here : m_wallHeight->value();
}

bool MainWindow::addSlabOpening(const QVector<QPointF>& outline)
{
    if (m_selection.size() != 1)
        return false;
    QJsonArray pts;
    for (const QPointF& p : outline)
        pts.append(QJsonArray{p.x(), p.y()});
    const QJsonObject r = bridge("add_slab_opening", {m_selection.first(),
        QString::fromUtf8(QJsonDocument(pts).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not cut the opening: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::copyToLevel(const QStringList& guids, const QString& storey)
{
    const QJsonObject r = bridge("copy_to_storey", {jsonList(guids), storey});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not copy"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n element(s) copied", nullptr, int(r.value("guids").toArray().size())));
    return true;
}

void MainWindow::copyToLevelDialog()
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select what to copy first"));
        return;
    }
    QStringList names, guids;
    for (const auto& s : bridge("storeys").value("storeys").toArray()) {
        const QJsonObject o = s.toObject();
        names << QStringLiteral("%1 (%2 m)").arg(o.value("name").toString(), QLocale().toString(o.value("elevation").toDouble(), 'f', 2));
        guids << o.value("guid").toString();
    }
    bool ok = false;
    const QString choice = QInputDialog::getItem(this, tr("Copy to level"), tr("Copy the selection to:"), names, 0, false, &ok);
    if (ok)
        copyToLevel(m_selection, guids.value(names.indexOf(choice)));
}

void MainWindow::buildVersions()
{
    // D75: everything about versions in one place: the Versions menu, which is also the title bar's
    // Versions button (it shows the current design option).
    QMenu* menu = new QMenu(tr("&Versions"), m_menuBar);
    menu->setObjectName(QStringLiteral("versionsMenu"));
    m_menuBar->insertMenu(m_helpMenu->menuAction(), menu);
    m_versionsMenu = menu;
    QAction* enable = menu->addAction(tr("&Enable versioning..."));
    enable->setObjectName(QStringLiteral("actionEnableVersioning"));
    enable->setToolTip(tr("Save the project as a .nic file, which keeps its versions and design options"));
    connect(enable, &QAction::triggered, this, &MainWindow::enableVersioningDialog);
    m_unversionedActions << enable;
    m_projectActions << menu->addSection(tr("Design options"));
    // refreshProject puts the options here, before New option...
    QAction* newOption = menu->addAction(tr("&New option..."));
    m_newOptionAction = newOption;
    m_projectActions << newOption;
    newOption->setObjectName(QStringLiteral("actionNewOption"));
    connect(newOption, &QAction::triggered, this, &MainWindow::newOptionDialog);
    QAction* deleteOptionAction = menu->addAction(tr("&Delete option..."));
    m_projectActions << deleteOptionAction;
    deleteOptionAction->setObjectName(QStringLiteral("actionDeleteOption"));
    connect(deleteOptionAction, &QAction::triggered, this, &MainWindow::deleteOptionDialog);
    QAction* combineAction = menu->addAction(tr("&Combine options..."));
    m_projectActions << combineAction;
    combineAction->setObjectName(QStringLiteral("actionCombineOptions"));
    combineAction->setToolTip(tr("Bring another design option's work into this one, choosing where both changed the same thing"));
    connect(combineAction, &QAction::triggered, this, &MainWindow::combineDialog);
    m_projectActions << menu->addSeparator();
    QAction* gitAction = menu->addAction(tr("&Git...")); // R4: remotes, token, sync, clone
    gitAction->setObjectName(QStringLiteral("actionGitDialog"));
    gitAction->setToolTip(tr("Remotes, the NicGit access token, fetch/push/pull and design options"));
    m_projectActions << gitAction;
    connect(gitAction, &QAction::triggered, this, [this] { gitDialog(1); });
    // Save version stays visible: in an unversioned project its shortcut says to enable versioning.
    QAction* pushAction = menu->addAction(tr("Push to remote...")); // R4 follow-up: Git remotes
    pushAction->setObjectName(QStringLiteral("actionPushRemote"));
    m_projectActions << pushAction;
    connect(pushAction, &QAction::triggered, this, &MainWindow::pushRemote);
    QAction* pullAction = menu->addAction(tr("Pull from remote..."));
    pullAction->setObjectName(QStringLiteral("actionPullRemote"));
    m_projectActions << pullAction;
    connect(pullAction, &QAction::triggered, this, &MainWindow::pullRemote);
    menu->addSeparator();
    QAction* saveVersionAction = menu->addAction(tr("Save &version..."));
    saveVersionAction->setObjectName(QStringLiteral("actionSaveVersion"));
    saveVersionAction->setShortcut(QKeySequence(Qt::CTRL | Qt::ALT | Qt::Key_S));
    connect(saveVersionAction, &QAction::triggered, this, &MainWindow::saveVersionDialog);
    QAction* milestoneAction = menu->addAction(tr("&Milestone..."));
    m_projectActions << milestoneAction;
    milestoneAction->setObjectName(QStringLiteral("actionAddMilestone"));
    milestoneAction->setToolTip(tr("Name the latest saved version (Concept, Schematic design, Tender...)"));
    connect(milestoneAction, &QAction::triggered, this, &MainWindow::milestoneDialog);
    QAction* revisionAction = menu->addAction(tr("New &revision...")); // D171
    revisionAction->setObjectName(QStringLiteral("actionNewRevision"));
    revisionAction->setToolTip(tr("Add a revision code and description; sheets can carry it in their title block"));
    connect(revisionAction, &QAction::triggered, this, &MainWindow::newRevisionDialog);
    QAction* objectHistoryAction = menu->addAction(tr("&Object history..."));
    m_projectActions << objectHistoryAction;
    objectHistoryAction->setObjectName(QStringLiteral("actionObjectHistory"));
    objectHistoryAction->setToolTip(tr("The versions that changed the selected element"));
    connect(objectHistoryAction, &QAction::triggered, this, &MainWindow::objectHistoryDialog);
    QAction* historyPanel = menu->addAction(tr("&History and compare"));
    m_projectActions << historyPanel;
    historyPanel->setObjectName(QStringLiteral("actionShowHistory"));
    historyPanel->setToolTip(tr("The History panel: the versions, and comparing two of them"));
    connect(historyPanel, &QAction::triggered, this, [this] { m_dock->raisePanel(QStringLiteral("history")); });
    for (QAction* a : std::as_const(m_projectActions))
        a->setVisible(false); // shown once the project is versioned

    m_optionGroup = new QActionGroup(this);
    m_versionsButton = new QToolButton(m_titleBar);
    m_versionsButton->setObjectName(QStringLiteral("versionsButton"));
    m_versionsButton->setAutoRaise(true);
    m_versionsButton->setPopupMode(QToolButton::InstantPopup);
    m_versionsButton->setToolButtonStyle(Qt::ToolButtonTextBesideIcon);
    m_versionsButton->setMenu(menu);
    const QColor text = palette().color(QPalette::WindowText);
    QIcon icon; // a branch: the design options
    for (const qreal dpr : {1.0, 1.5, 2.0}) {
        QPixmap branch(QSize(16, 16) * dpr);
        branch.setDevicePixelRatio(dpr);
        branch.fill(Qt::transparent);
        QPainter p(&branch);
        p.setRenderHint(QPainter::Antialiasing);
        p.setPen(QPen(text, 1.3));
        p.drawLine(QPointF(5, 5.1), QPointF(5, 10.9));
        p.drawEllipse(QPointF(5, 3.5), 1.6, 1.6);
        p.drawEllipse(QPointF(5, 12.5), 1.6, 1.6);
        p.drawEllipse(QPointF(11.5, 4.5), 1.6, 1.6);
        QPainterPath arc(QPointF(11.5, 6.1));
        arc.cubicTo(QPointF(11.5, 9.5), QPointF(5, 8), QPointF(5, 10.9));
        p.drawPath(arc);
        p.end();
        icon.addPixmap(branch);
    }
    m_versionsButton->setIcon(icon);
    m_titleBar->setTrailing(m_versionsButton);
    updateVersionsButton();
}

void MainWindow::updateVersionsButton()
{
    if (m_versioned) {
        m_versionsButton->setText(m_currentOption);
        m_versionsButton->setToolTip(tr("Design option %1: switch options, save versions, history").arg(m_currentOption));
    } else {
        m_versionsButton->setText(tr("Versions"));
        m_versionsButton->setToolTip(tr("This project keeps no versions yet: enable versioning to save versions and design options"));
    }
}

void MainWindow::enableVersioningDialog()
{
    if (m_versioned || m_quiet)
        return;
    const QString current = m_document.value("path").toString();
    const QString start = current.isEmpty()
        ? QDir(m_prefs.defaultProjectFolder()).filePath(QStringLiteral("Untitled.nic")) : current;
    QString path = QFileDialog::getSaveFileName(this, tr("Enable versioning"), start,
        tr("NicBim project (*.nic)"));
    if (path.isEmpty())
        return;
    if (QFileInfo(path).suffix().compare(QLatin1String("nic"), Qt::CaseInsensitive) != 0)
        path += QStringLiteral(".nic");
    saveAs(path); // a .nic keeps the history: its first version is the model as it is
}

void MainWindow::buildPalette()
{
    // The View group's two commands that aren't drawing tools.
    auto* newPlan = new QAction(tr("New &plan tab"), this);
    newPlan->setObjectName(QStringLiteral("actionNewPlanTab"));
    newPlan->setToolTip(tr("Open the active level's floor plan in its own tab"));
    connect(newPlan, &QAction::triggered, this, [this] { openPlanTab(m_levels->activeStorey()); });
    auto* newSheet = new QAction(tr("New &sheet"), this);
    newSheet->setObjectName(QStringLiteral("actionNewSheet"));
    newSheet->setToolTip(tr("Add a sheet and open it"));
    connect(newSheet, &QAction::triggered, this,
        [this] { newSheetDialog(m_settings.value("sheet_paper").toString(QStringLiteral("A1"))); });
    // Mirror is a tool like the others: it shows as active while it is.
    QAction* mirror = findChild<QAction*>(QStringLiteral("actionMirror"));
    mirror->setCheckable(true);
    m_toolActions.insert(int(Tool::Mirror), mirror);

    auto act = [this](const char* name) { return findChild<QAction*>(QLatin1String(name)); };
    auto tool = [this](Tool t) { return m_toolActions.value(int(t)); };
    // The selection mode as a palette tool (owner feedback): after a cut there is a visible way back
    // to the controls, besides Esc and choosing any other tool.
    auto* selectTool = new QAction(tr("&Select"), this);
    selectTool->setObjectName(QStringLiteral("actionSelectTool"));
    selectTool->setCheckable(true);
    selectTool->setToolTip(tr("Select and edit: click an element, drag a box, or choose another tool"));
    connect(selectTool, &QAction::triggered, this, [this] { setTool(Tool::None); });
    selectTool->setChecked(true); // selection is the starting mode
    m_toolActions.insert(int(Tool::None), selectTool);
    m_palette = new ToolPalette(this);
    m_palette->addGroup(QStringLiteral("3d"), {selectTool, tool(Tool::Wall), tool(Tool::Slab), tool(Tool::Column),
        tool(Tool::Beam), tool(Tool::CurtainWall), tool(Tool::Door), tool(Tool::Window), tool(Tool::Stair), tool(Tool::Railing), tool(Tool::Roof), tool(Tool::Room),
        tool(Tool::RoomSeparator), tool(Tool::Area),
        tool(Tool::SlabOpening), tool(Tool::PlaceModel), tool(Tool::Object)});
    m_palette->addGroup(QStringLiteral("plane"), {tool(Tool::Text), tool(Tool::Dimension),
        tool(Tool::Leader), tool(Tool::Mark), tool(Tool::Grid), tool(Tool::Line), tool(Tool::Polyline),
        tool(Tool::ArcCircle), tool(Tool::Rectangle), tool(Tool::Fill), tool(Tool::Tag), tool(Tool::AngleDimension),
        tool(Tool::RadialDimension), tool(Tool::LevelDimension), tool(Tool::NorthArrow), tool(Tool::ScaleBar),
        tool(Tool::Cloud)});
    m_palette->addGroup(QStringLiteral("view"), {tool(Tool::Section), tool(Tool::Elevation),
        tool(Tool::Detail), newPlan, newSheet});
    m_palette->addGroup(QStringLiteral("edit"), {tool(Tool::Move), tool(Tool::Rotate),
        tool(Tool::Stretch), tool(Tool::Split), tool(Tool::Trim), tool(Tool::Join), mirror, act("actionCopyToLevel"), tool(Tool::Measure)});
    // D407: the user's tools, in their order. MEP tools join later (buildEngineeringMenu).
    m_palette->setTools(m_prefs.toolbarTools());
    connect(m_palette, &ToolPalette::toolsChanged, this, [this](const QStringList& names) {
        m_prefs.setValue(QStringLiteral("toolbar_tools"), QJsonArray::fromStringList(names));
        if (!m_quiet)
            m_prefs.save();
    });
    connect(m_palette, &ToolPalette::used, this, [this] {
        if (m_palette->window() != this)
            activateWindow(); // floating: the keyboard goes back to the drawing
    });
    m_palette->setMode(ToolPalette::modeFromKey(m_prefs.value(QStringLiteral("palette_mode")).toString()));
    connect(m_palette, &ToolPalette::modeChanged, this, [this](ToolPalette::Mode mode) {
        m_prefs.setValue(QStringLiteral("palette_mode"), ToolPalette::modeKey(mode));
        if (!m_quiet)
            m_prefs.save();
    });
    ads::CDockWidget* toolsDock = m_dock->addLeft(QStringLiteral("tools"), tr("Tools"), m_palette);
    QMenu* paletteMenu = m_palette->contextMenu();
    paletteMenu->addSeparator();
    m_customizeTools = new QAction(tr("&Customize tools..."), this);
    m_customizeTools->setObjectName(QStringLiteral("actionCustomizeTools"));
    connect(m_customizeTools, &QAction::triggered, this, [this] { ToolbarDialog(m_palette, this).exec(); });
    paletteMenu->addAction(m_customizeTools);
    paletteMenu->addSeparator();
    QAction* floatTools = paletteMenu->addAction(tr("&Float"));
    floatTools->setObjectName(QStringLiteral("actionFloatTools"));
    connect(floatTools, &QAction::triggered, toolsDock, [toolsDock] { toolsDock->setFloating(); });
    QAction* dockTools = paletteMenu->addAction(tr("&Dock on the left"));
    dockTools->setObjectName(QStringLiteral("actionDockTools"));
    connect(dockTools, &QAction::triggered, m_dock, &DockLayout::dockLeft);
    QAction* hideTools = paletteMenu->addAction(tr("&Auto-hide"));
    hideTools->setObjectName(QStringLiteral("actionAutoHideTools"));
    hideTools->setCheckable(true);
    connect(hideTools, &QAction::triggered, toolsDock, [toolsDock](bool on) { toolsDock->setAutoHide(on); });
    connect(paletteMenu, &QMenu::aboutToShow, toolsDock, [toolsDock, floatTools, hideTools] {
        floatTools->setEnabled(!toolsDock->isFloating());
        hideTools->setEnabled(!toolsDock->isFloating());
        hideTools->setChecked(toolsDock->isAutoHide());
    });
    // View > Panels: a panel closed with its x comes back from here (D71); D92: pin any as a
    // permanent tab (no close button, always shown), remembered in the preferences.
    m_viewMenu->addSeparator();
    QMenu* panels = m_viewMenu->addMenu(tr("&Panels"));
    panels->setObjectName(QStringLiteral("panelsMenu"));
    for (const char* key : {"tools", "tree", "properties", "layers", "cutplanes", "history", "undo", "drawings",
                            "sheets", "assistant"})
        if (ads::CDockWidget* d = m_dock->manager()->findDockWidget(QLatin1String(key))) {
            const QString k = QLatin1String(key);
            const bool pinned = m_prefs.pinnedPanels().contains(k);
            m_dock->setPanelPinned(k, pinned);
            panels->addAction(d->toggleViewAction());
            if (k != QLatin1String("tools")) {
                auto* pin = panels->addAction(tr("Pin %1").arg(d->windowTitle()));
                pin->setObjectName(QStringLiteral("pinPanel_") + k);
                pin->setCheckable(true);
                pin->setChecked(pinned);
                connect(pin, &QAction::toggled, this, [this, k, pin](bool on) {
                    m_dock->setPanelPinned(k, on);
                    QStringList pinnedPanels = m_prefs.pinnedPanels();
                    if (on && !pinnedPanels.contains(k))
                        pinnedPanels << k;
                    else if (!on)
                        pinnedPanels.removeAll(k);
                    m_prefs.setValue(QStringLiteral("pinned_panels"), QJsonArray::fromStringList(pinnedPanels));
                    if (!m_quiet)
                        m_prefs.save();
                    Q_UNUSED(pin);
                });
            }
        }
    // D90: the panels used now and then cost no tab until opened (then closable): from here, the
    // Panels button of the panel area and their own commands.
    panels->addSeparator();
    const std::pair<const char*, const char*> rare[] = {{"actionFindSelect", "panel-findselect"},
        {"actionCheckModel", "panel-checks"}, {"actionObjectLibrary", "panel-library"}, {"actionSchedules", "panel-schedules"}};
    for (const auto& [name, icon] : rare)
        if (QAction* a = act(name)) {
            a->setIcon(themedIcon(QLatin1String(icon)));
            panels->addAction(a);
        }
    buildConsoleActions(); // D82
    if (QAction* console = act("actionConsole"))
        console->setIcon(themedIcon(QStringLiteral("panel-console")));
    m_dock->setPanelsMenu(panels);
}

void MainWindow::newSheetDialog(const QString& paper)
{
    bool ok = m_quiet;
    const QString title = m_quiet ? QString()
        : QInputDialog::getText(this, tr("New sheet"), tr("Title:"), QLineEdit::Normal, QString(), &ok);
    if (ok) {
        const QString number = addSheet(paper, title);
        if (!number.isEmpty())
            openSheet(number);
    }
}

void MainWindow::refreshProject()
{
    const QJsonObject s = bridge("project_state");
    const QJsonObject history = s.value("versioned").toBool() ? bridge("history", {QStringLiteral("200")}) : QJsonObject();
    applyProjectState(s, history, documentState());
}

void MainWindow::applyProjectState(const QJsonObject& s, const QJsonObject& history, const QJsonObject& doc)
{
    m_versioned = s.value("versioned").toBool();
    for (QAction* a : std::as_const(m_projectActions))
        a->setVisible(m_versioned);
    for (QAction* a : std::as_const(m_unversionedActions))
        a->setVisible(!m_versioned);
    for (QAction* a : std::as_const(m_optionActions)) { // may be the action being triggered: later
        m_versionsMenu->removeAction(a);
        m_optionGroup->removeAction(a);
        a->setParent(nullptr);
        a->deleteLater();
    }
    m_optionActions.clear();
    QString option;
    if (!m_versioned) {
        if (!m_projectFolder.isEmpty())
            QTimer::singleShot(0, this, &MainWindow::notePolicy); // no policy: no locks
        m_projectFolder.clear();
        m_history->setVersions({});
        endCompare();
    } else {
        if (const QString folder = s.value("folder").toString(); folder != m_projectFolder) {
            m_projectFolder = folder;
            m_policyNoted.clear();
            if (!m_quiet)
                bridge("policy_refresh"); // D399: returns at once; the request runs on its own thread
            QTimer::singleShot(0, this, &MainWindow::notePolicy);
        }
        option = s.value("option").toString();
        for (const auto& o : s.value("options").toArray()) {
            const QString name = o.toString();
            auto* a = new QAction(name, m_versionsMenu);
            a->setObjectName(QStringLiteral("option:") + name);
            a->setCheckable(true);
            a->setChecked(name == option);
            m_optionGroup->addAction(a);
            m_versionsMenu->insertAction(m_newOptionAction, a);
            connect(a, &QAction::triggered, this, [this, name] {
                if (name != m_currentOption && !switchOption(name))
                    refreshProject(); // the check goes back to the current option
            });
            m_optionActions << a;
        }
        m_history->setVersions(history.value("versions").toArray());
    }
    m_currentOption = option;
    restartGitFetchTimer();
    updateVersionsButton();
    QString name = doc.value("untitled").toBool() ? tr("Untitled") : doc.value("name").toString();
    if (m_versioned)
        name += QStringLiteral(" (%1)").arg(option);
    if (doc.value("read_only").toBool())
        name += QStringLiteral(" [%1]").arg(tr("read-only"));
    setWindowTitle(QStringLiteral("NicBim — %1[*]").arg(name));
    setWindowModified(isDirty());
    if (m_assistant)
        m_assistant->refreshSessions(); // D111: the picker follows the project that is open
}

bool MainWindow::openPath(const QString& path)
{
    const QFileInfo info(path);
    if (info.isDir())
        return openProject(path);
    if (info.suffix().compare(QLatin1String("nic"), Qt::CaseInsensitive) == 0)
        return openNic(path);
    return openIfc(path);
}

// Before opening another file: the unsaved-work question, and the open file's recovery copy goes (the
// user saved or discarded). The open document stays attached until the new one has opened, so a file
// that fails to open (locked, damaged, cancelled) changes nothing.
bool MainWindow::prepareToOpen()
{
    if (!maybeSave())
        return false;
    stopAgentLive();
    stopLoading();
    bridge("clear_recovery");
    return true;
}

bool MainWindow::closeDocument()
{
    if (!maybeSave())
        return false;
    stopAgentLive();
    stopLoading();
    bridge("close_document");
    return true;
}

// A lock held by someone else: ask (quiet mode: read-only).
bool MainWindow::askReadOnly(const QJsonObject& r)
{
    if (!r.contains("locked"))
        return false;
    if (m_quiet)
        return true;
    return QMessageBox::question(this, tr("File in use"),
               tr("%1\nOpen it read-only?").arg(r.value("error").toString()),
               QMessageBox::Open | QMessageBox::Cancel, QMessageBox::Open) == QMessageBox::Open;
}

bool MainWindow::openNic(const QString& path, bool readOnly)
{
    if (!prepareToOpen())
        return false;
    QJsonObject r = bridge("open_nic", {path, readOnly ? QStringLiteral("1") : QString()});
    if (!r.value("ok").toBool() && askReadOnly(r))
        r = bridge("open_nic", {path, QStringLiteral("1")});
    if (!r.value("ok").toBool()) {
        if (!r.contains("locked"))
            showError(tr("Could not open the file"), r.value("error").toString());
        return false;
    }
    endCompare();
    openFile(r.value("path").toString());
    rememberRecent(path);
    return true;
}

MainWindow::LargeIfc MainWindow::askLargeIfc(const QString& path, double mb)
{
    const QString file = QFileInfo(path).fileName();
    if (m_quiet)
        return m_largeIfcAnswer ? m_largeIfcAnswer(file, mb) : LargeIfc::MakeNic;
    QMessageBox box(QMessageBox::Question, tr("Open IFC"),
        tr("%1 is a large model (%2 MB).").arg(file, QLocale().toString(mb, 'f', mb < 10.0 ? 1 : 0)), QMessageBox::Cancel, this);
    box.setInformativeText(tr("Making a NicBim project from it can take several minutes.\n\n"
        "Editing the IFC directly opens it at once, without version history, options, compare or "
        "combine, and project settings (cut height, layer states, drawing scale, units) aren't kept. "
        "You can make a .nic later with File > Save As."));
    QPushButton* make = box.addButton(tr("Make a .nic project"), QMessageBox::AcceptRole);
    QPushButton* direct = box.addButton(tr("Edit the IFC directly"), QMessageBox::AcceptRole);
    box.setDefaultButton(make);
    box.exec();
    return box.clickedButton() == make ? LargeIfc::MakeNic
        : box.clickedButton() == direct ? LargeIfc::EditIfc : LargeIfc::Cancel;
}

bool MainWindow::openIfc(const QString& path)
{
    bool direct = m_prefs.openIfc() == QLatin1String("edit_ifc");
    QJsonObject beside;
    if (!direct) {
        // asked before anything changes, so Cancel leaves the open document as it was
        beside = bridge("nic_beside", {path});
        const double mb = QFileInfo(path).size() / 1e6, limit = m_prefs.largeIfcMb();
        if (!beside.value("exists").toBool() && limit > 0.0 && mb > limit) {
            const LargeIfc answer = askLargeIfc(path, mb);
            if (answer == LargeIfc::Cancel)
                return false;
            direct = answer == LargeIfc::EditIfc;
        }
    }
    if (!prepareToOpen())
        return false;
    if (direct) {
        openFile(path);
        rememberRecent(path);
        m_askImportStatus = true; // once it has loaded
        return true;
    }
    QString nic = beside.value("nic").toString();
    if (beside.value("exists").toBool()) {
        auto answer = QMessageBox::Open;
        if (!m_quiet) {
            QMessageBox box(QMessageBox::Question, tr("Open IFC"),
                tr("%1 already exists next to %2.").arg(QFileInfo(nic).fileName(), QFileInfo(path).fileName()),
                QMessageBox::Open | QMessageBox::Cancel, this);
            QPushButton* make = box.addButton(tr("Make a new one"), QMessageBox::AcceptRole);
            box.setDefaultButton(QMessageBox::Open);
            box.exec();
            answer = box.clickedButton() == make ? QMessageBox::Save
                : box.clickedButton() == box.button(QMessageBox::Open) ? QMessageBox::Open : QMessageBox::Cancel;
        }
        if (answer == QMessageBox::Open)
            return openNic(nic);
        if (answer == QMessageBox::Cancel)
            return false;
        nic = beside.value("free").toString();
    }
    const QString label = tr("Making %1...").arg(QFileInfo(nic).fileName());
    m_status->showMessage(label);
    const QJsonObject r = bridgeInBackground("import_ifc", {path, nic},
        label + QLatin1Char('\n') + tr("Large models can take several minutes."));
    if (!r.value("ok").toBool()) {
        showError(tr("Could not make the project file"), r.value("error").toString());
        return false;
    }
    endCompare();
    openFile(r.value("path").toString());
    rememberRecent(nic);
    m_askImportStatus = true; // once loaded; the .nic's first version stays the IFC as it was
    maybeFetchOnOpen();
    return true;
}

bool MainWindow::openProject(const QString& folder, bool readOnly)
{
    if (!prepareToOpen())
        return false;
    QJsonObject r = bridge("open_folder", {folder, readOnly ? QStringLiteral("1") : QString()});
    if (!r.value("ok").toBool() && askReadOnly(r))
        r = bridge("open_folder", {folder, QStringLiteral("1")});
    if (!r.value("ok").toBool()) {
        if (!r.contains("locked"))
            showError(tr("Could not open the project"), r.value("error").toString());
        return false;
    }
    endCompare();
    openFile(r.value("path").toString());
    rememberRecent(folder);
    maybeFetchOnOpen();
    return true;
}

void MainWindow::rememberRecent(const QString& path)
{
    m_prefs.addRecent(QDir::toNativeSeparators(QFileInfo(path).absoluteFilePath()));
    m_prefs.save();
}

void MainWindow::fillRecentMenu()
{
    m_recentMenu->clear();
    for (const QString& p : m_prefs.recent())
        m_recentMenu->addAction(p, this, [this, p] { openPath(p); });
    if (m_recentMenu->isEmpty())
        m_recentMenu->addAction(tr("(none)"))->setEnabled(false);
}

void MainWindow::openProjectDialog()
{
    const QString folder = QFileDialog::getExistingDirectory(this, tr("Open a NicBim project folder"),
        m_prefs.defaultProjectFolder());
    if (!folder.isEmpty())
        openProject(folder);
}

bool MainWindow::saveVersion(const QString& message)
{
    if (!commitVersion(message))
        return false; // (the bridge packs a .nic when its history changes)
    refreshProject();
    if (m_prefs.gitPushAfterSave())
        pushQuiet();
    return true;
}

bool MainWindow::commitVersion(const QString& message)
{
    const QJsonObject r = bridgeInBackground("save_version", {message},
        tr("Saving the version...\nThe model is decomposed and written to the project; large models can take a few minutes."));
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("No version saved: %1").arg(r.value("error").toString()));
        if (r.value("blocked").toBool()) {
            // M6: a blocking pre-commit check lists the elements that failed, so the save can be fixed.
            QStringList details;
            for (const auto& value : r.value("checks").toArray()) {
                const QJsonObject check = value.toObject();
                if (!check.value("failed").toBool())
                    continue;
                details << QStringLiteral("%1 (%2)").arg(check.value("title").toString(), check.value("mode").toString());
                for (const auto& issueValue : check.value("issues").toArray()) {
                    const QJsonObject issue = issueValue.toObject();
                    QStringList elements;
                    const QJsonArray labels = issue.value("labels").toArray();
                    const QJsonArray guids = issue.value("guids").toArray();
                    for (int i = 0; i < guids.size(); ++i)
                        elements << QStringLiteral("%1 [%2]").arg(i < labels.size() ? labels[i].toString() : QString(),
                            guids[i].toString());
                    details << QStringLiteral("  %1%2").arg(issue.value("message").toString(),
                        elements.isEmpty() ? QString() : QStringLiteral(" — %1").arg(elements.join(QStringLiteral(", "))));
                }
                if (check.value("total").toInt() > check.value("issues").toArray().size())
                    details << tr("  ... and %n more issue(s)", nullptr,
                        check.value("total").toInt() - int(check.value("issues").toArray().size()));
            }
            if (!m_quiet) {
                QMessageBox box(this);
                box.setIcon(QMessageBox::Warning);
                box.setWindowTitle(tr("Version not saved"));
                box.setText(tr("A blocking check did not pass. Fix these elements or change the check in the Checks panel."));
                box.setInformativeText(r.value("error").toString());
                box.setDetailedText(details.join(QLatin1Char('\n')));
                box.exec();
            }
        }
        refreshProject();
        return false;
    }
    m_savesSinceVersion = 0;
    m_sinceVersion.restart();
    afterEdit();
    refreshProject();
    QString text = tr("Version saved: %1 added, %2 modified, %3 removed")
                       .arg(r.value("added").toInt()).arg(r.value("modified").toInt()).arg(r.value("removed").toInt());
    int warnings = 0;
    for (const auto& value : r.value("checks").toArray()) {
        const QJsonObject check = value.toObject();
        if (check.value("failed").toBool() && check.value("mode").toString() == QLatin1String("warn"))
            ++warnings;
    }
    if (warnings > 0)
        text += QStringLiteral(" ") + tr("(checks recorded %n warning(s))", nullptr, warnings); // M6
    m_status->showMessage(text);
    return true;
}

void MainWindow::pushRemote()
{
    if (!m_versioned) {
        cloneProjectDialog();
        return;
    }
    const QJsonArray remotes = bridge("remotes").value("remotes").toArray();
    if (remotes.isEmpty()) {
        gitDialog(0); // the Remote tab explains the server and the token
        return;
    }
    QString remote;
    if (remotes.size() == 1) {
        remote = remotes[0].toObject().value("name").toString();
    } else {
        QStringList names;
        for (const auto& value : remotes)
            names << value.toObject().value("name").toString();
        bool ok = false;
        remote = QInputDialog::getItem(this, tr("Push to remote"), tr("Remote:"), names, 0, false, &ok);
        if (!ok)
            return;
    }
    const QJsonObject r = bridgeInBackground("push",
        {remote, QString(), QStringLiteral("false"), m_prefs.gitPushTags() ? QStringLiteral("true") : QStringLiteral("false")},
        tr("Pushing to the remote..."));
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Push failed: %1").arg(r.value("error").toString()));
        return;
    }
    m_status->showMessage(tr("Pushed %1 to %2").arg(r.value("branch").toString(), remote));
    refreshProject();
}

void MainWindow::pullRemote()
{
    if (!m_versioned) {
        cloneProjectDialog();
        return;
    }
    const QJsonArray remotes = bridge("remotes").value("remotes").toArray();
    if (remotes.isEmpty()) {
        gitDialog(0);
        return;
    }
    QString remote;
    if (remotes.size() == 1) {
        remote = remotes[0].toObject().value("name").toString();
    } else {
        QStringList names;
        for (const auto& value : remotes)
            names << value.toObject().value("name").toString();
        bool ok = false;
        remote = QInputDialog::getItem(this, tr("Pull from remote"), tr("Remote:"), names, 0, false, &ok);
        if (!ok)
            return;
    }
    QString mode = m_prefs.gitPullDiverged();
    QJsonObject r = bridgeInBackground("pull", {remote, QString(), QString(), QString(), mode},
        tr("Pulling from the remote..."));
    if (!r.value("ok").toBool() && r.value("error").toString().contains(QLatin1String("diverged"))) {
        QMessageBox box(this);
        box.setWindowTitle(tr("Pull from remote"));
        box.setText(tr("This option and the remote have both changed. How should they be brought together?"));
        box.setInformativeText(tr("A record merge uses NicBim's object merge, never Git's text merge."));
        QPushButton* merge = box.addButton(tr("Merge with NicBim"), QMessageBox::AcceptRole);
        QPushButton* theirs = box.addButton(tr("Use the remote"), QMessageBox::DestructiveRole);
        QPushButton* ours = box.addButton(tr("Use this option"), QMessageBox::DestructiveRole);
        box.addButton(QMessageBox::Cancel);
        box.exec();
        if (box.clickedButton() == merge)
            mode = QStringLiteral("merge");
        else if (box.clickedButton() == theirs)
            mode = QStringLiteral("force_remote");
        else if (box.clickedButton() == ours)
            mode = QStringLiteral("force_local");
        else
            return;
        r = bridgeInBackground("pull", {remote, QString(), QString(), QString(), mode},
            tr("Pulling from the remote..."));
    }
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Pull failed: %1").arg(r.value("error").toString()));
        return;
    }
    m_status->showMessage(tr("Pulled %1 from %2").arg(r.value("branch").toString(), remote));
    switchOption(m_currentOption); // reopen the pulled state
}

void MainWindow::gitDialog(int tab)
{
    if (!m_versioned && tab != 3) {
        cloneProjectDialog();
        return;
    }
    GitDialog dialog([this](const char* fn, const QStringList& args) { return bridge(fn, args); },
        m_prefs, m_versioned, this);
    const GitDialog::Tab which = tab == 0 ? GitDialog::Tab::Remote
        : tab == 1 ? GitDialog::Tab::Sync
        : tab == 2 ? GitDialog::Tab::Options
        : GitDialog::Tab::Clone;
    dialog.setTab(which);
    dialog.exec();
    if (dialog.changed())
        refreshProject();
    if (!dialog.cloneFolder().isEmpty()) {
        openProject(dialog.cloneFolder());
        return;
    }
    if (!dialog.switchTo().isEmpty()) {
        switchOption(dialog.switchTo());
        return;
    }
    if (dialog.needsReload() && m_versioned)
        switchOption(m_currentOption);
}

void MainWindow::cloneProjectDialog()
{
    GitDialog dialog([this](const char* fn, const QStringList& args) { return bridge(fn, args); },
        m_prefs, m_versioned, this);
    dialog.setTab(GitDialog::Tab::Clone);
    dialog.exec();
    if (!dialog.cloneFolder().isEmpty())
        openProject(dialog.cloneFolder());
    else if (dialog.changed())
        refreshProject();
}

void MainWindow::applyThemePreference()
{
    applyTheme(m_prefs.theme());
}

void MainWindow::applyNetworkPreferences()
{
    const QString proxy = m_prefs.httpProxy();
    if (proxy.isEmpty()) {
        if (!m_proxySet)
            return; // leave a system proxy in the environment alone
        for (const char* key : {"https_proxy", "http_proxy", "all_proxy"})
            qunsetenv(key);
        m_proxySet = false;
        return;
    }
    for (const char* key : {"https_proxy", "http_proxy", "all_proxy"})
        qputenv(key, proxy.toUtf8());
    m_proxySet = true;
}

void MainWindow::applyFolderPreferences()
{
    bridge("set_app_folders", {m_prefs.backupFolder(), m_prefs.cacheFolder(), m_prefs.pluginFolder()});
}

void MainWindow::restartGitFetchTimer()
{
    if (!m_gitFetchTimer)
        return;
    m_gitFetchTimer->stop();
    if (m_versioned && !m_quiet && m_prefs.gitFetchMinutes() > 0)
        m_gitFetchTimer->start(m_prefs.gitFetchMinutes() * 60000);
}

void MainWindow::gitAutoFetch()
{
    if (!m_versioned || m_gitFetching || m_quiet)
        return;
    const QJsonArray remotes = bridge("remotes").value("remotes").toArray();
    if (remotes.isEmpty())
        return;
    QString remote;
    for (const auto& value : remotes) {
        const QJsonObject item = value.toObject();
        if (item.value("name").toString() == QLatin1String("origin")) {
            remote = QStringLiteral("origin");
            break;
        }
        if (remote.isEmpty())
            remote = item.value("name").toString();
    }
    m_gitFetching = true;
    QApplication::setOverrideCursor(Qt::WaitCursor);
    const QJsonObject r = bridge("git_fetch", {remote});
    QApplication::restoreOverrideCursor();
    m_gitFetching = false;
    if (r.value("ok").toBool())
        m_status->showMessage(tr("Fetched %1").arg(remote));
}

namespace {

// The protected areas of a policy_state answer (D399), by the name the user sees.
QStringList policyAreas(const QJsonObject& state)
{
    static const QHash<QString, const char*> labels{
        {QStringLiteral("levels"), QT_TRANSLATE_NOOP("kimbim::MainWindow", "Levels and grids")},
        {QStringLiteral("project"), QT_TRANSLATE_NOOP("kimbim::MainWindow", "Project info and location")},
        {QStringLiteral("graphics"), QT_TRANSLATE_NOOP("kimbim::MainWindow", "Graphic standards")},
        {QStringLiteral("sheets"), QT_TRANSLATE_NOOP("kimbim::MainWindow", "Title blocks")},
        {QStringLiteral("types"), QT_TRANSLATE_NOOP("kimbim::MainWindow", "Types and materials")},
        {QStringLiteral("rules"), QT_TRANSLATE_NOOP("kimbim::MainWindow", "Rules")}};
    QStringList names;
    for (const auto& v : state.value("areas").toArray()) {
        const QJsonObject area = v.toObject();
        const char* label = labels.value(area.value("id").toString());
        names << (label ? QCoreApplication::translate("kimbim::MainWindow", label) : area.value("label").toString());
    }
    return names;
}

} // namespace

// D399: the first change to a protected area is named once. It never blocks: the server decides.
void MainWindow::notePolicy()
{
    const QJsonObject state = m_versioned ? bridge("policy_state") : QJsonObject();
    m_policyLocked.clear();
    for (const auto& area : state.value("locked").toArray())
        m_policyLocked.insert(area.toString());
    m_levels->setLocked(m_policyLocked.contains(QStringLiteral("levels")));
    if (state.value("reading").toBool() && !m_policyWaiting) { // the server or a large version still answers
        m_policyWaiting = true;
        QTimer::singleShot(500, this, [this] {
            m_policyWaiting = false;
            notePolicy();
        });
    }
    QStringList fresh;
    for (const QString& name : policyAreas(state)) {
        if (!m_policyNoted.contains(name))
            fresh << name;
        m_policyNoted.insert(name);
    }
    if (!fresh.isEmpty()) // after the caller's own message
        QTimer::singleShot(0, this, [this, fresh] {
            m_status->showMessage(tr("Needs approval from a lead: %1").arg(fresh.join(QStringLiteral(", "))));
        });
}

// D399: a lock in the dialogs that edit a protected area. The dialog works as usual.
void MainWindow::lockProtected(QDialog& dialog, const QString& area)
{
    auto* buttons = dialog.findChild<QDialogButtonBox*>();
    if (!buttons || !m_policyLocked.contains(area))
        return;
    const QString text = tr("A change needs approval from a lead");
    auto* lock = new QPushButton(themedIcon(QStringLiteral("lock")), QString(), &dialog);
    lock->setObjectName(QStringLiteral("policyLock"));
    lock->setFlat(true);
    lock->setAutoDefault(false);
    lock->setToolTip(text);
    lock->setAccessibleName(text);
    buttons->addButton(lock, QDialogButtonBox::HelpRole);
    connect(lock, &QPushButton::clicked, lock,
        [lock, text] { QToolTip::showText(lock->mapToGlobal(QPoint(0, lock->height())), text, lock); });
}

void MainWindow::maybeFetchOnOpen()
{
    if (m_prefs.gitFetchOnOpen())
        gitAutoFetch();
}

void MainWindow::pushQuiet()
{
    if (!m_versioned)
        return;
    const QJsonArray remotes = bridge("remotes").value("remotes").toArray();
    if (remotes.isEmpty())
        return;
    QString remote;
    for (const auto& value : remotes) {
        const QJsonObject item = value.toObject();
        if (item.value("name").toString() == QLatin1String("origin")) {
            remote = QStringLiteral("origin");
            break;
        }
        if (remote.isEmpty())
            remote = item.value("name").toString();
    }
    const QJsonObject r = bridgeInBackground("push",
        {remote, QString(), QStringLiteral("false"), m_prefs.gitPushTags() ? QStringLiteral("true") : QStringLiteral("false")},
        tr("Pushing the new version..."));
    m_status->showMessage(r.value("ok").toBool()
        ? tr("Pushed the new version to %1").arg(remote)
        : tr("Version saved, but the push failed: %1").arg(r.value("error").toString()));
}

void MainWindow::saveVersionDialog()
{
    if (!m_versioned) {
        m_status->showMessage(tr("Enable versioning first (Versions menu)"));
        return;
    }
    const QJsonObject changes = bridge("version_changes");
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Save version"));
    auto* layout = new QVBoxLayout(&dialog);
    layout->addWidget(new QLabel(tr("%1 added, %2 modified, %3 removed since the last version")
                                     .arg(changes.value("added").toInt()).arg(changes.value("modified").toInt())
                                     .arg(changes.value("removed").toInt()), &dialog));
    auto* list = new QListWidget(&dialog);
    for (const auto& v : changes.value("items").toArray()) {
        const QJsonObject o = v.toObject();
        list->addItem(QStringLiteral("%1 · %2 · %3").arg(o.value("kind").toString(), o.value("type").toString(),
            o.value("name").toString().isEmpty() ? o.value("guid").toString() : o.value("name").toString()));
    }
    layout->addWidget(list);
    layout->addWidget(new QLabel(tr("What changed (the version's message):"), &dialog));
    auto* message = new QLineEdit(&dialog);
    message->setObjectName(QStringLiteral("versionMessage"));
    layout->addWidget(message);
    // D399: the policy of the project's server. It informs; the server decides what enters an option.
    const QJsonObject policy = bridge("policy_state", {QStringLiteral("1")});
    if (const QStringList areas = policyAreas(policy); !areas.isEmpty()) {
        auto* approval = new QLabel(tr("Needs approval from a lead: %1").arg(areas.join(QStringLiteral(", "))), &dialog);
        approval->setObjectName(QStringLiteral("versionApproval"));
        approval->setWordWrap(true);
        layout->addWidget(approval);
    }
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Save | QDialogButtonBox::Cancel, &dialog);
    QLineEdit* option = nullptr;
    if (policy.value("push_refused").toBool()) { // a version saved here could not be pushed
        layout->addWidget(new QLabel(tr("%1 is protected. Save to design option:").arg(m_currentOption), &dialog));
        option = new QLineEdit(policy.value("suggested").toString(), &dialog);
        option->setObjectName(QStringLiteral("versionOption"));
        layout->addWidget(option);
        connect(option, &QLineEdit::textChanged, buttons, [buttons](const QString& name) {
            buttons->button(QDialogButtonBox::Save)->setEnabled(!name.trimmed().isEmpty());
        });
    }
    layout->addWidget(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    if (option && option->text().trimmed() != m_currentOption && !createOption(option->text().trimmed()))
        return;
    saveVersion(message->text());
}

QJsonArray MainWindow::history()
{
    return bridge("history", {QStringLiteral("200")}).value("versions").toArray();
}

bool MainWindow::compareWith(const QString& revA, const QString& revB)
{
    const QJsonObject r = bridgeInBackground("compare", {revA, revB},
        tr("Comparing the versions...\nLarge models can take a few minutes."));
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not compare: %1").arg(r.value("error").toString()));
        return false;
    }
    QHash<QString, QColor> colors;
    for (const auto& v : r.value("added").toArray())
        colors.insert(v.toObject().value("guid").toString(), HistoryPanel::addedColor());
    for (const auto& v : r.value("modified").toArray())
        colors.insert(v.toObject().value("guid").toString(), HistoryPanel::modifiedColor());
    m_viewport->setElementColors(colors);
    m_compareA = revA;
    m_compareB = revB;
    m_history->setChanges(r);
    m_status->showMessage(tr("Compare: %1 added, %2 modified, %3 removed")
                                 .arg(r.value("added").toArray().size()).arg(r.value("modified").toArray().size())
                                 .arg(r.value("removed").toArray().size()));
    return true;
}

void MainWindow::endCompare()
{
    m_viewport->clearElementColors();
    m_compareA.clear();
    m_compareB.clear();
    m_history->setChanges({});
}

int MainWindow::compareChangeCount() const
{
    return m_history->changeCount();
}

bool MainWindow::createOption(const QString& name)
{
    const QJsonObject r = bridge("create_option", {name});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not create the option"), r.value("error").toString());
        return false;
    }
    refreshProject();
    m_status->showMessage(tr("Now working on option %1").arg(name));
    return true;
}

bool MainWindow::addMilestone(const QString& name, const QString& message)
{
    const QJsonObject r = bridge("create_milestone", {name, message});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not add the milestone"), r.value("error").toString());
        return false;
    }
    refreshProject();
    m_status->showMessage(tr("Milestone %1 marks the latest version").arg(name));
    return true;
}

void MainWindow::milestoneDialog()
{
    if (hasUnversionedWork() && !m_quiet) {
        const auto answer = QMessageBox::question(this, tr("Milestone"),
            tr("A milestone names a saved version. Save a version of your changes first?"),
            QMessageBox::Save | QMessageBox::Cancel, QMessageBox::Save);
        if (answer != QMessageBox::Save)
            return;
        saveVersionDialog();
        if (hasUnversionedWork())
            return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Milestone"));
    auto* form = new QFormLayout(&dialog);
    auto* name = new QComboBox(&dialog);
    name->setEditable(true);
    name->addItems({tr("Concept"), tr("Schematic design"), tr("Design development"), tr("Permit"), tr("Tender"),
        tr("Construction")});
    name->setMinimumWidth(260);
    auto* note = new QLineEdit(&dialog);
    form->addRow(tr("Name:"), name);
    form->addRow(tr("Note:"), note);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    if (dialog.exec() == QDialog::Accepted && !name->currentText().trimmed().isEmpty())
        addMilestone(name->currentText().trimmed(), note->text().trimmed());
}

bool MainWindow::combineOptions(const QString& option, const QJsonObject& choices)
{
    const QJsonObject r = bridgeInBackground("combine_options",
        {option, QString::fromUtf8(QJsonDocument(choices).toJson(QJsonDocument::Compact))},
        tr("Combining the options...\nLarge models can take a few minutes."));
    if (!r.value("ok").toBool()) {
        showError(tr("Could not combine the options"), r.value("error").toString());
        return false;
    }
    const QString status = r.value("status").toString();
    if (status == QLatin1String("up_to_date")) {
        m_status->showMessage(tr("This option already contains everything in %1").arg(option));
        return true;
    }
    endCompare();
    openFile(r.value("path").toString());
    // Colour what the other option brought (green) and what was chosen in a conflict (orange) once
    // the combined model is shown.
    QHash<QString, QColor> colors;
    for (const auto& g : r.value("from_theirs").toArray())
        colors.insert(g.toString(), HistoryPanel::addedColor());
    for (const auto& g : r.value("resolved").toArray())
        colors.insert(g.toString(), HistoryPanel::modifiedColor());
    auto connection = std::make_shared<QMetaObject::Connection>();
    *connection = connect(this, &MainWindow::loadFinished, this, [this, colors, connection, status, option](int, bool stopped) {
        disconnect(*connection);
        if (stopped)
            return;
        m_viewport->setElementColors(colors);
        refreshProject();
        m_status->showMessage(status == QLatin1String("fast_forward")
                ? tr("This option now has %1's latest version").arg(option)
                : tr("Combined with %1: review it (changes from %1 in green, your choices in orange), then Save version or Discard").arg(option));
    });
    return true;
}

void MainWindow::combineDialog()
{
    if (!m_versioned) {
        m_status->showMessage(tr("Combining needs a versioned project with design options"));
        return;
    }
    if (hasUnversionedWork() && !resolveUnsavedForSwitch())
        return;
    QStringList others;
    for (const auto& o : bridge("options").value("options").toArray())
        if (o.toString() != m_currentOption)
            others << o.toString();
    if (others.isEmpty()) {
        m_status->showMessage(tr("There is no other option to combine with"));
        return;
    }
    CombineDialog dialog([this](const char* fn, const QStringList& args) { return bridge(fn, args); }, others, this);
    connect(&dialog, &CombineDialog::elementActivated, this, [this](const QString& guid) {
        m_viewport->selectGuids({guid});
        setSelection({guid});
    });
    if (dialog.exec() == QDialog::Accepted)
        combineOptions(dialog.option(), dialog.resolutions());
}

bool MainWindow::deleteOption(const QString& name)
{
    const QJsonObject r = bridge("delete_option", {name});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not delete the option"), r.value("error").toString());
        return false;
    }
    refreshProject();
    m_status->showMessage(tr("Option %1 deleted").arg(name));
    return true;
}

void MainWindow::newRevisionDialog()
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("New revision"));
    auto* form = new QFormLayout(&dialog);
    auto* code = new QLineEdit(&dialog);
    code->setObjectName(QStringLiteral("revisionCode"));
    auto* date = new QLineEdit(&dialog);
    date->setObjectName(QStringLiteral("revisionDate"));
    date->setPlaceholderText(tr("today"));
    auto* description = new QLineEdit(&dialog);
    description->setObjectName(QStringLiteral("revisionDescription"));
    form->addRow(tr("Code:"), code);
    form->addRow(tr("Date:"), date);
    form->addRow(tr("Description:"), description);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    if (dialog.exec() != QDialog::Accepted || code->text().trimmed().isEmpty())
        return;
    const QJsonObject r = bridge("save_revision", {code->text().trimmed(), date->text().trimmed(),
        description->text().trimmed()});
    if (!r.value("ok").toBool()) {
        showError(tr("Revisions"), r.value("error").toString());
        return;
    }
    m_status->showMessage(tr("Revision %1 saved").arg(code->text().trimmed()));
}

void MainWindow::deleteOptionDialog()
{
    QStringList others;
    for (const auto& o : bridge("options").value("options").toArray())
        if (o.toString() != m_currentOption && o.toString() != QLatin1String("main"))
            others << o.toString();
    if (others.isEmpty()) {
        m_status->showMessage(tr("No other option to delete (the current one and main can't be deleted)"));
        return;
    }
    bool ok = false;
    const QString name = QInputDialog::getItem(this, tr("Delete option"), tr("Option to delete:"), others, 0, false, &ok);
    if (!ok)
        return;
    if (QMessageBox::warning(this, tr("Delete option"),
            tr("Delete the design option %1 and its versions? Milestones on it are kept.").arg(name),
            QMessageBox::Yes | QMessageBox::Cancel, QMessageBox::Cancel)
        == QMessageBox::Yes)
        deleteOption(name);
}

QJsonObject MainWindow::objectHistory(const QString& guid)
{
    return bridge("element_history", {guid});
}

QJsonObject MainWindow::beforeAfter(const QString& guid, const QString& revA, const QString& revB)
{
    return bridge("before_after", {guid, revA, revB});
}

void MainWindow::objectHistoryDialog()
{
    if (m_selection.size() != 1) {
        m_status->showMessage(tr("Select one element to see its history"));
        return;
    }
    const QString guid = m_selection.first();
    const QJsonObject r = objectHistory(guid);
    if (!r.value("ok").toBool()) {
        showError(tr("Object history"), r.value("error").toString());
        return;
    }
    QDialog dialog(this);
    dialog.setObjectName(QStringLiteral("objectHistoryDialog"));
    dialog.setWindowTitle(tr("Object history"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* table = new QTableWidget(&dialog);
    const QStringList headers = {tr("Version"), tr("Change"), tr("Author"), tr("Date")};
    table->setColumnCount(int(headers.size()));
    table->setHorizontalHeaderLabels(headers);
    table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    table->setSelectionBehavior(QAbstractItemView::SelectRows);
    table->setSelectionMode(QAbstractItemView::SingleSelection);
    const QJsonArray versions = r.value("versions").toArray();
    table->setRowCount(int(versions.size()));
    const QHash<QString, QString> changes = {{QStringLiteral("added"), tr("added")}, {QStringLiteral("modified"), tr("modified")},
        {QStringLiteral("removed"), tr("removed")}, {QStringLiteral("unsaved"), tr("unsaved changes")}};
    for (int i = 0; i < versions.size(); ++i) {
        const QJsonObject v = versions[i].toObject();
        QStringList marks;
        for (const auto& m : v.value("milestones").toArray())
            marks << m.toString();
        QString title = v.value("message").toString();
        if (!marks.isEmpty())
            title = QStringLiteral("◆ %1 — %2").arg(marks.join(QStringLiteral(", ")), title);
        auto* first = new QTableWidgetItem(v.value("change").toString() == QLatin1String("unsaved") ? tr("(not saved yet)") : title);
        first->setData(Qt::UserRole, v.value("id").toString());
        table->setItem(i, 0, first);
        table->setItem(i, 1, new QTableWidgetItem(changes.value(v.value("change").toString())));
        table->setItem(i, 2, new QTableWidgetItem(v.value("author").toString()));
        const qint64 t = v.value("time").toInteger();
        table->setItem(i, 3, new QTableWidgetItem(t ? QLocale().toString(QDateTime::fromSecsSinceEpoch(t), QLocale::ShortFormat) : QString()));
    }
    table->horizontalHeader()->setStretchLastSection(true);
    table->resizeColumnsToContents();
    table->setMinimumSize(560, 260);
    layout->addWidget(new QLabel(tr("Versions that changed this element (or its properties), newest first:"), &dialog));
    layout->addWidget(table);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    QPushButton* compareButton = buttons->addButton(tr("Before/after with current..."), QDialogButtonBox::ActionRole);
    compareButton->setEnabled(false);
    connect(table, &QTableWidget::itemSelectionChanged, &dialog, [table, compareButton] {
        const auto items = table->selectedItems();
        compareButton->setEnabled(!items.isEmpty() && table->item(items.first()->row(), 0)->data(Qt::UserRole).toString() != QLatin1String("WORKING"));
    });
    connect(compareButton, &QPushButton::clicked, &dialog, [this, table, guid] {
        const auto items = table->selectedItems();
        if (!items.isEmpty())
            beforeAfterDialog(guid, table->item(items.first()->row(), 0)->data(Qt::UserRole).toString(), QStringLiteral("WORKING"));
    });
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    layout->addWidget(buttons);
    dialog.exec();
}

void MainWindow::beforeAfterDialog(const QString& guid, const QString& revA, const QString& revB)
{
    const QJsonObject r = beforeAfter(guid, revA, revB);
    if (!r.value("ok").toBool()) {
        showError(tr("Before/after"), r.value("error").toString());
        return;
    }
    QDialog dialog(this);
    dialog.setObjectName(QStringLiteral("beforeAfterDialog"));
    dialog.setWindowTitle(tr("Before/after"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* only = new QCheckBox(tr("Only what changed"), &dialog);
    only->setChecked(true);
    auto* table = new QTableWidget(&dialog);
    const auto label = [](const QString& rev) {
        return rev == QLatin1String("WORKING") ? tr("Current") : rev.left(8);
    };
    table->setColumnCount(3);
    table->setHorizontalHeaderLabels({tr("Field"), tr("Before (%1)").arg(label(revA)), tr("After (%1)").arg(label(revB))});
    table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    const QJsonArray rows = r.value("rows").toArray();
    table->setRowCount(int(rows.size()));
    for (int i = 0; i < rows.size(); ++i) {
        const QJsonObject row = rows[i].toObject();
        const bool changed = row.value("changed").toBool();
        const QStringList cells = {row.value("field").toString(), row.value("before").toString(), row.value("after").toString()};
        for (int c = 0; c < 3; ++c) {
            auto* item = new QTableWidgetItem(cells[c]);
            if (changed && c > 0)
                item->setBackground(HistoryPanel::modifiedColor().lighter(160));
            table->setItem(i, c, item);
        }
        table->item(i, 0)->setData(Qt::UserRole, changed);
    }
    const auto filter = [table, only] {
        for (int i = 0; i < table->rowCount(); ++i)
            table->setRowHidden(i, only->isChecked() && !table->item(i, 0)->data(Qt::UserRole).toBool());
    };
    connect(only, &QCheckBox::toggled, &dialog, filter);
    filter();
    table->horizontalHeader()->setStretchLastSection(true);
    table->resizeColumnsToContents();
    table->setMinimumSize(640, 320);
    if (!r.value("before_exists").toBool())
        layout->addWidget(new QLabel(tr("The element did not exist in the earlier version."), &dialog));
    if (!r.value("after_exists").toBool())
        layout->addWidget(new QLabel(tr("The element was deleted in the later version."), &dialog));
    layout->addWidget(only);
    layout->addWidget(table);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    layout->addWidget(buttons);
    dialog.exec();
}

void MainWindow::newOptionDialog()
{
    bool ok = false;
    const QString name = QInputDialog::getText(this, tr("New design option"), tr("Name of the option:"), QLineEdit::Normal,
        QString(), &ok);
    if (ok && !name.trimmed().isEmpty())
        createOption(name.trimmed());
}

bool MainWindow::resolveUnsavedForSwitch()
{
    if (!hasUnversionedWork())
        return true;
    if (m_quiet)
        return false; // never a modal dialog in quiet mode
    const auto answer = QMessageBox::warning(this, tr("Unsaved changes"),
        tr("Save a version of your changes before switching options?"),
        QMessageBox::Save | QMessageBox::Discard | QMessageBox::Cancel, QMessageBox::Save);
    if (answer == QMessageBox::Save) {
        saveVersionDialog();
        return !hasUnversionedWork();
    }
    if (answer == QMessageBox::Discard)
        return bridge("discard_changes").value("ok").toBool();
    return false;
}

bool MainWindow::switchOption(const QString& name)
{
    if (!resolveUnsavedForSwitch())
        return false;
    const QJsonObject r = bridge("switch_option", {name});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not switch options"), r.value("error").toString());
        return false;
    }
    endCompare();
    openFile(r.value("path").toString());
    return true;
}

bool MainWindow::discardChanges()
{
    const QJsonObject r = bridge("discard_changes");
    if (!r.value("ok").toBool())
        return false;
    endCompare();
    openFile(r.value("path").toString());
    return true;
}

static QPointF dragTarget(Snapper& snapper, QPointF start, QPointF current, double tolerance, Qt::KeyboardModifiers m)
{
    return snapper.snap(current, tolerance, &start, m & Qt::ShiftModifier).point;
}

void MainWindow::dragMoveTo(QPointF start, QPointF current, double tolerance, Qt::KeyboardModifiers modifiers)
{
    if (m_selection.isEmpty())
        return;
    const QPointF delta = dragTarget(m_twoPointTool->snapper(), start, current, tolerance, modifiers) - start;
    // Preview: the selection's footprint where it would go, plus the drag line.
    double x0, y0, z0, x1, y1, z1;
    const Bnd_Box box = m_viewport->boundsOf(m_selection);
    QVector<Viewport::PreviewBox> boxes;
    if (!box.IsVoid()) {
        box.Get(x0, y0, z0, x1, y1, z1);
        const QPointF a(x0 + delta.x(), y0 + delta.y()), b(x1 + delta.x(), y0 + delta.y()),
            c(x1 + delta.x(), y1 + delta.y()), d(x0 + delta.x(), y1 + delta.y());
        for (const auto& [p, q] : {std::pair{a, b}, std::pair{b, c}, std::pair{c, d}, std::pair{d, a}})
            boxes.push_back({p, q, 0.04, z0, z1});
    }
    boxes.push_back({start, start + delta, 0.03, m_levels->activeElevation(), m_levels->activeElevation() + 0.02});
    m_viewport->setPreviewBoxes(boxes);
    m_status->showMessage(tr("Move %1 (Ctrl: copy, Alt: detach joined walls, Shift: straight)")
                                 .arg(formatLength(std::hypot(delta.x(), delta.y()))));
}

bool MainWindow::dragFinished(QPointF start, QPointF current, double tolerance, Qt::KeyboardModifiers modifiers)
{
    m_viewport->setPreviewBoxes({});
    const QPointF delta = dragTarget(m_twoPointTool->snapper(), start, current, tolerance, modifiers) - start;
    if (std::hypot(delta.x(), delta.y()) < 1e-4)
        return false;
    if (modifiers & Qt::ControlModifier) // Archicad: Ctrl while dragging makes a copy
        return copySelection(delta);
    return moveSelection(delta, modifiers & Qt::AltModifier);
}

void MainWindow::refreshLayers()
{
    refreshLayerState();
    refreshGraphics(); // new and changed elements get the purpose's styles
    refreshUnderlays(); // D85: their layers' states
}

void MainWindow::refreshLayerState()
{
    const QJsonObject state = bridge("layer_members"); // one pass over the model per edit
    const QJsonObject members = state.value("layers").toObject();
    QJsonArray listing;
    for (auto it = members.constBegin(); it != members.constEnd(); ++it) // QJsonObject keys are sorted
        listing.append(QJsonObject{{"name", it.key()}, {"count", it.value().toArray().size()}});
    QSet<QString> hidden, locked;
    for (auto it = members.constBegin(); it != members.constEnd(); ++it)
        for (const auto& g : it.value().toArray()) {
            if (m_hiddenLayers.contains(it.key()))
                hidden.insert(g.toString());
            if (m_lockedLayers.contains(it.key()))
                locked.insert(g.toString());
        }
    const QJsonObject inModels = bridge("model_elements");
    const QString active = m_levels->activeStorey();
    if (m_levels->activeIsModel()) { // drawing a model: only that model
        const QJsonArray mine = inModels.value("models").toObject().value(active).toArray();
        QSet<QString> keep;
        for (const auto& g : mine)
            keep.insert(g.toString());
        for (const QString& g : m_viewport->guids())
            if (!keep.contains(g))
                hidden.insert(g);
    } else {
        for (const auto& g : inModels.value("guids").toArray())
            hidden.insert(g.toString());
    }
    m_instanceOf.clear();
    m_instanceMembers.clear();
    const QJsonObject instances = bridge("instance_members").value("instances").toObject();
    for (auto it = instances.constBegin(); it != instances.constEnd(); ++it)
        for (const auto& g : it.value().toArray()) {
            m_instanceOf.insert(g.toString(), it.key());
            m_instanceMembers[it.key()] << g.toString();
        }
    hidden.unite(phaseHidden()); // D234: the phase filter hides like a layer (Show all keeps it)
    m_viewport->setLayerState(hidden, locked);
    m_layersPanel->setLayers(listing, state.value("active").toString(), m_hiddenLayers, m_lockedLayers);
    m_status->setLayers(members.keys(), state.value("active").toString(), m_hiddenLayers);
    QStringList names;
    for (const auto& v : bridge("views").value("views").toArray())
        names << v.toObject().value("name").toString();
    m_layersPanel->setViews(names, m_currentView);
}

void MainWindow::refreshGraphics()
{
    applyGraphics(bridge("graphics_state"));
}

void MainWindow::applyGraphics(const QJsonObject& state)
{
    m_viewport->setGraphics(Graphics::fromJson(state), m_prefs.trueLineWeights());
    const Graphics& g = m_viewport->graphics();
    const LineStyle pen = g.pen(g.currentPen());
    m_status->setPen(g.currentPen(), pen.color, pen.weight);
    m_status->setPurposes(g.purposes(), g.purpose());
    m_status->setStatusForNew(m_settings.value("status_for_new").toString(QStringLiteral("new")));
    if (m_sheetsPanel)
        m_sheetsPanel->setPurposes(g.purposes(), m_settings.value("sheet_purposes").toObject());
}

bool MainWindow::customizePurpose(const QString& penSet, const QString& visibility, const QString& overrides,
    const QString& layers, const QString& renovation)
{
    const QJsonObject reply = bridge("graphics_tables");
    QString name = reply.value("purpose").toString();
    QJsonObject purposes = reply.value("tables").toObject().value("purposes").toObject();
    QStringList builtins;
    for (const auto& b : reply.value("builtins").toObject().value("purposes").toArray())
        builtins << b.toString();
    const QString keep = purposes.value(name).toObject().value("renovation").toString(QStringLiteral("Everything"));
    if (builtins.contains(name)) // the built-ins stay as they are
        name = tr("%1 (modified)").arg(name);
    purposes.insert(name, QJsonObject{{"pen_set", penSet}, {"visibility", visibility}, {"overrides", overrides},
        {"layers", layers.isEmpty() ? QJsonValue() : QJsonValue(layers)},
        {"renovation", renovation.isEmpty() ? keep : renovation}});
    if (!setGraphics(QString::fromUtf8(QJsonDocument(QJsonObject{{"purposes", purposes}}).toJson(QJsonDocument::Compact))))
        return false;
    return setPurpose(name);
}

void MainWindow::editPurposePieces()
{
    const QJsonObject reply = bridge("graphics_tables");
    const QJsonObject tables = reply.value("tables").toObject();
    const QJsonObject current = tables.value("purposes").toObject().value(reply.value("purpose").toString()).toObject();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Purpose: %1").arg(reply.value("purpose").toString()));
    auto* form = new QFormLayout(&dialog);
    auto combo = [&](const QString& table, const QString& value, bool none) {
        auto* c = new QComboBox(&dialog);
        if (none)
            c->addItem(tr("(keep the layers as they are)"), QString());
        for (const QString& k : tables.value(table).toObject().keys())
            c->addItem(k, k);
        c->setCurrentIndex(std::max(0, c->findData(value)));
        return c;
    };
    QComboBox* pens = combo(QStringLiteral("pen_sets"), current.value("pen_set").toString(), false);
    QComboBox* vis = combo(QStringLiteral("visibility_sets"), current.value("visibility").toString(), false);
    QComboBox* ovr = combo(QStringLiteral("override_sets"), current.value("overrides").toString(), false);
    QComboBox* lay = combo(QStringLiteral("layer_combinations"), current.value("layers").toString(), true);
    QComboBox* reno = combo(QStringLiteral("renovation_filters"), current.value("renovation").toString(QStringLiteral("Everything")), false);
    form->addRow(tr("Pen set:"), pens);
    form->addRow(tr("Visibility set:"), vis);
    form->addRow(tr("Graphic overrides:"), ovr);
    form->addRow(tr("Layer combination:"), lay);
    form->addRow(tr("Renovation filter:"), reno);
    // D74: what this purpose changes, as a key (the same rows a sheet's legend prints).
    auto* legendTitle = new QLabel(tr("Legend"), &dialog);
    QFont bold = legendTitle->font();
    bold.setBold(true);
    legendTitle->setFont(bold);
    form->addRow(legendTitle);
    const Graphics& g = m_viewport->graphics();
    if (g.legend().isEmpty())
        form->addRow(new QLabel(tr("Everything is drawn with its element styles"), &dialog));
    for (const LegendEntry& e : g.legend()) {
        QPixmap swatch(30, 14);
        swatch.fill(Qt::transparent);
        if (const ElementStyle* s = g.style(e.style)) {
            QPainter p(&swatch);
            p.fillRect(swatch.rect().adjusted(1, 1, -1, -1), s->fill.isValid() ? s->fill : s->surface.value_or(QColor(Qt::transparent)));
            QPen pen(s->cut.color, 2, s->cut.dash.isEmpty() ? Qt::SolidLine : Qt::DashLine);
            p.setPen(pen);
            p.drawRect(swatch.rect().adjusted(1, 1, -2, -2));
        }
        auto* icon = new QLabel(&dialog);
        icon->setPixmap(swatch);
        form->addRow(icon, new QLabel(e.source == QLatin1String("renovation") ? renovationLabel(e.key) : e.label, &dialog));
    }
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    if (dialog.exec() == QDialog::Accepted)
        customizePurpose(pens->currentData().toString(), vis->currentData().toString(), ovr->currentData().toString(),
            lay->currentData().toString(), reno->currentData().toString());
}

bool MainWindow::setSheetPurpose(const QString& number, const QString& purpose)
{
    const QJsonObject r = bridge("set_sheet_purpose", {number, purpose});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    m_settings = bridge("project_settings").value("settings").toObject();
    if (m_drawingViews.contains(QStringLiteral("sheet:") + number))
        regenerateDrawing(QStringLiteral("sheet:") + number);
    refreshGraphics();
    setWindowModified(isDirty());
    return true;
}

bool MainWindow::setRenovationStatus(const QString& status)
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select the elements first"));
        return false;
    }
    const QJsonObject r = bridge("set_status", {jsonList(m_selection), status});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    afterEdit(r); // restyles through the graphics (a status may hide or restyle the elements)
    refreshProperties();
    return true;
}

bool MainWindow::setStatusForNew(const QString& status)
{
    const QJsonObject r = bridge("set_status_for_new", {status});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    m_settings = bridge("project_settings").value("settings").toObject();
    m_status->setStatusForNew(status);
    setWindowModified(isDirty());
    return true;
}

bool MainWindow::markUnmarked(const QString& status)
{
    if (bridge("unmarked").value("count").toInt() == 0) {
        m_status->showMessage(tr("Every element already has a renovation status"));
        return false;
    }
    const QJsonObject r = bridge("mark_unmarked", {status});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n element(s) marked", nullptr, r.value("changed").toInt()));
    return true;
}

void MainWindow::askImportStatus()
{
    if (!m_prefs.askImportStatus())
        return;
    const int count = bridge("unmarked").value("count").toInt();
    if (count == 0)
        return;
    // D91: the project's default for unmarked elements (Existing) is the offered answer.
    const QString fallback = m_settings.value("ifc_status_default").toString(QStringLiteral("existing"));
    QString answer = m_importStatusAnswer;
    if (!m_quiet) {
        QMessageBox box(QMessageBox::Question, tr("Renovation status"),
            tr("%n element(s) have no renovation status. Mark them as:", nullptr, count), QMessageBox::NoButton, this);
        QPushButton* existing = box.addButton(renovationLabel(QStringLiteral("existing")), QMessageBox::AcceptRole);
        QPushButton* demolish = box.addButton(renovationLabel(QStringLiteral("demolish")), QMessageBox::AcceptRole);
        QPushButton* leave = box.addButton(tr("Leave them (they count as New)"), QMessageBox::RejectRole);
        box.setDefaultButton(fallback == QLatin1String("demolish") ? demolish
                             : fallback == QLatin1String("existing") ? existing
                                                                      : leave);
        box.setEscapeButton(leave);
        auto* again = new QCheckBox(tr("Don't ask again"), &box);
        box.setCheckBox(again);
        box.exec();
        if (again->isChecked()) {
            m_prefs.setValue(QStringLiteral("ask_import_status"), false);
            m_prefs.save();
        }
        answer = box.clickedButton() == existing ? QStringLiteral("existing")
            : box.clickedButton() == demolish    ? QStringLiteral("demolish")
                                                 : QString();
    }
    if (!answer.isEmpty())
        markUnmarked(answer);
}

bool MainWindow::setCurrentPen(int pen)
{
    const QJsonObject r = bridge("set_current_pen", {QString::number(pen)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    m_settings = bridge("project_settings").value("settings").toObject();
    const QStringList notes = m_viewport->annotationGuids();
    for (const QString& g : m_viewport->selectedGuids())
        if (notes.contains(g)) // the annotations' pens are model data: undoable, and the drawings follow
            afterEdit(bridge("set_annotation_pen", {g, QString::number(pen)}));
    refreshGraphics();
    refreshAnnotations();
    setWindowModified(isDirty());
    return true;
}

void MainWindow::regenerateOpenDrawings()
{
    for (const QString& guid : m_drawingViews.keys())
        regenerateDrawing(guid);
}

bool MainWindow::setPurpose(const QString& name)
{
    const QJsonObject r = bridge("set_purpose", {name});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    m_settings = bridge("project_settings").value("settings").toObject();
    m_hiddenLayers.clear();
    m_lockedLayers.clear();
    for (const auto& v : r.value("hidden_layers").toArray())
        m_hiddenLayers.insert(v.toString());
    for (const auto& v : r.value("locked_layers").toArray())
        m_lockedLayers.insert(v.toString());
    refreshLayers(); // the purpose's layer combination; then the graphics
    refreshAnnotations();
    regenerateOpenDrawings();
    setWindowModified(isDirty());
    return true;
}

bool MainWindow::setGraphics(const QString& changesJson)
{
    const QJsonObject r = bridge("set_graphics", {changesJson});
    if (!r.value("ok").toBool()) {
        if (m_quiet)
            m_status->showMessage(r.value("error").toString());
        else
            showError(tr("Could not change the graphics"), r.value("error").toString());
        return false;
    }
    m_settings = bridge("project_settings").value("settings").toObject();
    refreshGraphics();
    refreshAnnotations();
    regenerateOpenDrawings();
    setWindowModified(isDirty());
    notePolicy();
    return true;
}

void MainWindow::setTrueLineWeights(bool on)
{
    m_prefs.setValue(QStringLiteral("true_line_weights"), on);
    m_prefs.save();
    refreshGraphics();
    refreshAnnotations();
}

void MainWindow::applyViewPreferences()
{
    Viewport::setFieldOfView(m_prefs.fieldOfView()); // D92
    Viewport::setBoxMode(Viewport::boxModeFrom(m_prefs.boxSelection())); // D92
    if (m_modifyTool)
        m_modifyTool->setJoinDefault(m_prefs.splitJoin()); // D92: split/trim pieces joined
    const QJsonArray home = m_prefs.value(QStringLiteral("home_view")).toArray();
    if (home.size() == 6)
        Viewport::setHomeView(gp_Dir(home.at(0).toDouble(), home.at(1).toDouble(), home.at(2).toDouble()),
            gp_Dir(home.at(3).toDouble(), home.at(4).toDouble(), home.at(5).toDouble()));
    else
        Viewport::setHomeView(viewDirection(HomeOrientation), viewUp(HomeOrientation));
    if (m_viewport && m_viewport->isPerspective())
        m_viewport->setPerspective(true); // re-apply the field of view to the open camera
    refreshNorthArrow();
}

// D92: the plan north arrow shows once true north is set (a preference turns it off).
void MainWindow::refreshNorthArrow()
{
    if (!m_viewport)
        return;
    const QJsonObject north = bridge("get_true_north");
    const bool on = m_prefs.northArrowPlans() && north.value("set").toBool();
    m_viewport->setNorthArrow(on, north.value("degrees").toDouble());
}

void MainWindow::applyTitleBarPreferences()
{
    if (m_levels)
        m_levels->setVisible(m_prefs.titleBarLevels());
    if (m_planCutButton)
        m_planCutButton->setVisible(m_prefs.titleBarCut());
    if (m_cutHeight)
        m_cutHeight->setVisible(m_prefs.titleBarCut());
    if (m_cutSeparator)
        m_cutSeparator->setVisible(m_prefs.titleBarCut());
    if (m_versionsButton)
        m_versionsButton->setVisible(m_prefs.titleBarVersions());
}

void MainWindow::applyToolbarPreferences()
{
    for (QToolBar* bar : findChildren<QToolBar*>()) {
        const QString name = bar->objectName();
        if (name.isEmpty())
            continue;
        // The proposal bar is for an agent's task and starts hidden; the others are part of the window.
        bar->setVisible(m_prefs.toolbarVisible(name, name != QLatin1String("proposalToolbar")));
    }
}

void MainWindow::refreshAnnotations()
{
    QVector<Viewport::Annotation> list;
    const QJsonObject data = bridge("annotations", {m_levels->activeStorey()});
    for (const auto& v : data.value("annotations").toArray()) {
        const QJsonObject o = v.toObject();
        Viewport::Annotation a{o.value("guid").toString(), o.value("kind").toString(), o.value("text").toString(), {},
            o.value("size").toDouble(2.5), o.value("pen").toInt(0)};
        for (const auto& p : o.value("points").toArray())
            a.points << QPointF(p.toArray().at(0).toDouble(), p.toArray().at(1).toDouble());
        readDrafting(o, &a); // D84 (DraftTools.cpp)
        list << a;
    }
    // Room stamps (Slice 18): kind "room", the stamp point first, then the outline.
    for (const auto& v : bridge("rooms", {m_levels->activeStorey()}).value("rooms").toArray()) {
        const QJsonObject o = v.toObject();
        const QJsonArray label = o.value("label").toArray();
        // D87: the stamp's text is the room stamp tag style's (name, number and area by default).
        const QString stamp = o.contains("stamp") ? o.value("stamp").toString()
            : o.value("name").toString() + QLatin1Char('\n') + o.value("number").toString() + QLatin1Char('\n')
                + QLocale().toString(o.value("area").toDouble(), 'f', 2) + QStringLiteral(" m²");
        Viewport::Annotation a{o.value("guid").toString(), QStringLiteral("room"), stamp,
            {QPointF(label.at(0).toDouble(), label.at(1).toDouble())}};
        for (const auto& p : o.value("points").toArray())
            a.points << QPointF(p.toArray().at(0).toDouble(), p.toArray().at(1).toDouble());
        list << a;
    }
    readStairSymbols(stairSymbolData(), &list); // D88: plan symbols of the level's stairs and ramps
    const QJsonObject plane = data.value("plane").toObject();
    gp_Trsf transform;
    if (!plane.isEmpty()) {
        const QJsonArray o = plane.value("origin").toArray();
        const QJsonArray x = plane.value("x").toArray();
        const QJsonArray y = plane.value("y").toArray();
        const QJsonArray n = plane.value("normal").toArray();
        if (o.size() == 3 && x.size() == 3 && y.size() == 3 && n.size() == 3) {
            transform.SetValues(x.at(0).toDouble(), y.at(0).toDouble(), n.at(0).toDouble(), o.at(0).toDouble(),
                                x.at(1).toDouble(), y.at(1).toDouble(), n.at(1).toDouble(), o.at(1).toDouble(),
                                x.at(2).toDouble(), y.at(2).toDouble(), n.at(2).toDouble(), o.at(2).toDouble());
        }
    }
    m_viewport->setAnnotations(list, plane.isEmpty() ? m_levels->activeElevation() : 0.0, transform);
    refreshModelLines();
    if (!m_selection.isEmpty())
        m_viewport->selectGuids(m_selection);
}

void MainWindow::refreshModelLines()
{
    QVector<QVector<gp_Pnt>> lines;
    for (const QJsonValue& v : bridge("model_lines").value("lines").toArray()) {
        QVector<gp_Pnt> line;
        for (const QJsonValue& p : v.toObject().value("points").toArray()) {
            const QJsonArray a = p.toArray();
            line << gp_Pnt(a.at(0).toDouble(), a.at(1).toDouble(), a.at(2).toDouble());
        }
        if (line.size() >= 2)
            lines << line;
    }
    if (m_viewport != nullptr)
        m_viewport->setModelLines(lines); // 3D view only: plan tabs have no model-line layer
}

void MainWindow::newLegendViewCommand()
{
    bool ok = false;
    const QString name = QInputDialog::getText(this, tr("New legend view"), tr("Name:"),
        QLineEdit::Normal, tr("Legend view"), &ok).trimmed();
    if (!ok || name.isEmpty())
        return;
    const QJsonObject r = bridge("create_legend_view", {name});
    if (!r.value("ok").toBool()) {
        showError(tr("New legend view"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    openPlanTab(r.value("guid").toString());
    m_status->showMessage(tr("Draw symbols and text on the legend view, then place it on a sheet"));
}

void MainWindow::placeLegendViewCommand()
{
    const QJsonArray sheets = bridge("sheets").value("sheets").toArray();
    const QJsonArray legends = bridge("legend_views").value("legend_views").toArray();
    if (sheets.isEmpty() || legends.isEmpty()) {
        showError(tr("Place legend view"), tr("Create a sheet and a legend view first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Place legend view"));
    auto* form = new QFormLayout(&dialog);
    auto* sheet = new QComboBox(&dialog);
    for (const QJsonValue& v : sheets) {
        const QJsonObject s = v.toObject();
        sheet->addItem(s.value("number").toString() + QStringLiteral("  ") + s.value("title").toString(),
                       s.value("number").toString());
    }
    auto* legend = new QComboBox(&dialog);
    for (const QJsonValue& v : legends) {
        const QJsonObject l = v.toObject();
        legend->addItem(l.value("name").toString(), l.value("guid").toString());
    }
    form->addRow(tr("Sheet:"), sheet);
    form->addRow(tr("Legend view:"), legend);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("place_legend_view",
        {sheet->currentData().toString(), legend->currentData().toString()});
    if (!r.value("ok").toBool()) {
        showError(tr("Place legend view"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Legend view placed on the sheet"));
}

void MainWindow::matchlineFromSelectionCommand()
{
    // W5.6: a selected line becomes a matchline with a label.
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select a line first"));
        return;
    }
    QJsonArray points;
    const QJsonObject data = bridge("annotations", {m_levels->activeStorey()});
    for (const QJsonValue& v : data.value("annotations").toArray()) {
        const QJsonObject a = v.toObject();
        if (a.value("guid").toString() != m_selection.first())
            continue;
        for (const QJsonValue& p : a.value("points").toArray())
            points.append(p);
    }
    if (points.size() != 2) {
        m_status->showMessage(tr("Select a line (two points)"));
        return;
    }
    bool ok = false;
    const QString label = QInputDialog::getText(this, tr("Matchline"), tr("Label:"),
        QLineEdit::Normal, tr("Match line"), &ok).trimmed();
    if (!ok || label.isEmpty())
        return;
    const QJsonArray a = points.at(0).toArray();
    const QJsonArray b = points.at(1).toArray();
    const QJsonObject r = bridge("create_matchline",
        {m_levels->activeStorey(), QString::number(a.at(0).toDouble(), 'g', 17),
         QString::number(a.at(1).toDouble(), 'g', 17), QString::number(b.at(0).toDouble(), 'g', 17),
         QString::number(b.at(1).toDouble(), 'g', 17), label});
    if (!r.value("ok").toBool()) {
        showError(tr("Matchline"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Matchline created"));
}

void MainWindow::modelLineFromSelectionCommand()
{
    // W12.4: 2D lines and polylines become 3D model lines at their level.
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select 2D lines or polylines first"));
        return;
    }
    int converted = 0;
    QString error;
    for (const QString& guid : m_selection) {
        const QJsonObject r = bridge("model_line_from_shape", {guid});
        if (!r.value("ok").toBool()) {
            error = r.value("error").toString();
            continue;
        }
        afterEdit(r);
        ++converted;
    }
    if (!error.isEmpty())
        showError(tr("Model line"), error);
    m_status->showMessage(tr("Converted to model lines: %n", nullptr, converted));
}

void MainWindow::symbolicLineFromSelectionCommand()
{
    // W12.4: select the host and a 2D line; the line becomes view-only and follows the host.
    if (m_selection.size() != 2) {
        m_status->showMessage(tr("Select the host element and a 2D line"));
        return;
    }
    QJsonObject r = bridge("symbolic_line_from_shape",
        {m_selection.at(0), m_selection.at(1)});
    if (!r.value("ok").toBool())
        r = bridge("symbolic_line_from_shape", {m_selection.at(1), m_selection.at(0)});
    if (!r.value("ok").toBool()) {
        showError(tr("Symbolic line"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Symbolic line created"));
}

bool MainWindow::addAnnotation(const QString& kind, const QVector<QPointF>& points, const QString& text)
{
    QJsonArray pts;
    for (const QPointF& p : points)
        pts.append(QJsonArray{p.x(), p.y()});
    const QJsonObject r = bridge("add_annotation", {m_levels->activeStorey(), kind,
        QString::fromUtf8(QJsonDocument(pts).toJson(QJsonDocument::Compact)), text});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not add it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

void MainWindow::annotationClick(QPointF p, Qt::KeyboardModifiers modifiers)
{
    if (m_tool == Tool::Leader) {
        m_annotationPoints << p;
        if (m_annotationPoints.size() == 1) {
            m_status->showMessage(tr("Leader: click where its text goes"));
            return;
        }
        const QVector<QPointF> pts = m_annotationPoints;
        m_annotationPoints.clear();
        bool ok = false;
        const QString text = m_quiet ? QStringLiteral("Note")
            : QInputDialog::getText(this, tr("Leader"), tr("Text:"), QLineEdit::Normal, QString(), &ok);
        if ((ok || m_quiet) && !text.trimmed().isEmpty())
            addAnnotation(QStringLiteral("leader"), pts, text.trimmed());
        m_status->showMessage(tr("Leader: click what it points at"));
        return;
    }
    if (m_tool == Tool::Dimension) {
        // Slice 15: Shift+click adds another point to the chain; a plain click after two points
        // places the dimension line (Archicad builds chains the same way, one click per point).
        const bool chainMore = m_annotationPoints.size() >= 2 && (modifiers & Qt::ShiftModifier);
        m_annotationPoints << p;
        if (m_annotationPoints.size() == 1)
            m_status->showMessage(tr("Dimension: click the second point"));
        else if (m_annotationPoints.size() == 2 || chainMore)
            m_status->showMessage(tr("Dimension: Shift+click to add a point, or click where the dimension line goes"));
        else {
            const QVector<QPointF> pts = m_annotationPoints;
            m_annotationPoints.clear();
            addAnnotation(QStringLiteral("dimension"), pts, QString());
            m_status->showMessage(tr("Dimension: click the first point to measure"));
        }
        return;
    }
    const bool mark = m_tool == Tool::Mark;
    bool ok = false;
    const QString text = QInputDialog::getText(this, mark ? tr("Mark") : tr("Text label"),
        mark ? tr("Tag (e.g. A, 1, R2):") : tr("Text:"), QLineEdit::Normal, QString(), &ok);
    if (ok && !text.trimmed().isEmpty())
        addAnnotation(mark ? QStringLiteral("mark") : QStringLiteral("text"), {p}, text.trimmed());
}

// ---------------------------------------------------------------- drawings (Slice 14)

void MainWindow::drawingClick(QPointF p, Qt::KeyboardModifiers modifiers)
{
    const bool section = m_tool == Tool::Section;
    const QString shape = m_sectionShape ? m_sectionShape->currentData().toString() : QStringLiteral("line");
    const QString kind = section ? QStringLiteral("section") : QStringLiteral("elevation");
    auto reset = [this] {
        m_annotationPoints.clear();
        m_sectionBulges.clear();
        m_sectionPathDone = false;
    };
    auto finish = [&](QPointF look) {
        QVector<QPointF> path = m_annotationPoints;
        if (shape == QLatin1String("curve") && path.size() > 2)
            path.removeLast(); // the arc's through point is not a vertex
        const QVector<double> bulges = m_sectionBulges;
        reset();
        createDrawing(kind, path, bulges, look, 0.0, m_levels->activeElevation());
        m_status->showMessage(section ? tr("Section: click where the section line starts")
                                     : tr("Elevation: click where the elevation line starts"));
    };
    if (m_annotationPoints.isEmpty()) { // the first point
        m_annotationPoints << p;
        m_sectionPathDone = false;
        m_status->showMessage(shape == QLatin1String("polyline")
                ? tr("Click the next corner; Enter finishes the line")
                : section ? tr("Section: click where the section line ends")
                          : tr("Elevation: click where the elevation line ends"));
        return;
    }
    if (shape == QLatin1String("polyline")) {
        if (m_sectionPathDone) {
            finish(p);
            return;
        }
        m_annotationPoints << p;
        m_status->showMessage(tr("Click the next corner; Enter finishes the line"));
        return;
    }
    if (shape == QLatin1String("curve")) {
        if (m_annotationPoints.size() == 1) {
            m_annotationPoints << p;
            m_status->showMessage(tr("Click a point on the arc"));
            return;
        }
        if (m_annotationPoints.size() == 2) {
            m_sectionBulges << bulgeThrough(m_annotationPoints[0], m_annotationPoints[1], p);
            m_annotationPoints << p; // kept as the arc's through point until the look click
            m_status->showMessage(tr("Click the side the drawing looks at"));
            return;
        }
        finish(p);
        return;
    }
    if (m_sectionPathDone) {
        finish(p);
        return;
    }
    if (m_annotationPoints.size() == 1) {
        m_annotationPoints << p;
        m_status->showMessage(tr("Click the side the drawing looks at (Shift+click adds a corner)"));
        return;
    }
    if (modifiers & Qt::ShiftModifier) { // D110: another corner, as in a dimension chain
        m_annotationPoints << p;
        m_sectionBulges << 0.0;
        m_status->showMessage(tr("Click the next corner, or the side the drawing looks at"));
        return;
    }
    finish(p);
}

bool MainWindow::createDrawing(const QString& kind, const QVector<QPointF>& path, const QVector<double>& bulges,
    QPointF look, double tilt, double base)
{
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    QJsonArray pts, arcs;
    for (const QPointF& p : path)
        pts.append(QJsonArray{p.x(), p.y()});
    for (int i = 0; i + 1 < path.size(); ++i)
        arcs.append(i < bulges.size() ? bulges[i] : 0.0);
    QString depth = QStringLiteral("-1"); // D173: infinite by default
    if (m_drawingDepthMode) {
        depth = m_drawingDepthMode->currentData().toString();
        if (depth == QLatin1String("1"))
            depth = QString::number(m_drawingDepth->value(), 'g', 17);
    }
    const QJsonObject r = bridge("create_drawing_path", {kind,
        QString::fromUtf8(QJsonDocument(pts).toJson(QJsonDocument::Compact)),
        QString::fromUtf8(QJsonDocument(arcs).toJson(QJsonDocument::Compact)),
        num(look.x()), num(look.y()), depth, num(tilt), num(base)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not add it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::createSectionFromCutPlane(int row)
{
    const QVector<CutPlane> planes = cutPlanes();
    if (row < 0 || row >= planes.size())
        return false;
    const CutPlane& plane = planes[row];
    if (plane.kind == CutPlane::Kind::Horizontal) {
        m_status->showMessage(tr("A horizontal cut plane cannot be a section: use a vertical or oblique one"));
        return false;
    }
    const QPointF horizontalNormal(plane.normal.X(), plane.normal.Y());
    const double hn = std::hypot(horizontalNormal.x(), horizontalNormal.y());
    if (hn < 1e-6) {
        m_status->showMessage(tr("This plane is horizontal: a section needs a vertical or oblique plane"));
        return false;
    }
    const gp_Dir d = plane.direction;
    const QPointF dir(d.X(), d.Y());
    const QPointF nh = horizontalNormal / hn;
    // Size the marker line to the building's extent plus a margin, so its cut crosses the model.
    Bnd_Box bounds = m_viewport->boundsOf({});
    double half = 5.0;
    if (!bounds.IsVoid()) {
        double x0, y0, z0, x1, y1, z1;
        bounds.Get(x0, y0, z0, x1, y1, z1);
        half = std::hypot(x1 - x0, y1 - y0) / 2.0 + 3.0;
    }
    const QPointF at(plane.point.X(), plane.point.Y());
    const double upZ = dir.x() * nh.y() - dir.y() * nh.x();
    const double tilt = std::atan2(plane.normal.Z() * upZ, hn) * 180.0 / M_PI;
    if (std::abs(tilt) >= 89.0) {
        m_status->showMessage(tr("This plane is almost horizontal: a section needs a vertical or oblique plane"));
        return false;
    }
    QVector<QPointF> path{at - dir * half, at + dir * half};
    if (!createDrawing(QStringLiteral("section"), path, {0.0}, at + nh, tilt, plane.point.Z()))
        return false;
    m_status->showMessage(tr("Section created from %1").arg(QString::fromStdString(plane.name)));
    return true;
}

QString MainWindow::drawingGuid(const QString& name)
{
    for (const auto& v : bridge("drawings").value("drawings").toArray())
        if (v.toObject().value("name").toString() == name)
            return v.toObject().value("guid").toString();
    return QString();
}

void MainWindow::refreshDrawings()
{
    const QJsonArray list = bridge("drawings").value("drawings").toArray();
    m_drawingsPanel->setDrawings(list);
    QVector<Viewport::Annotation> markers;
    QHash<QString, QJsonObject> byGuid;
    for (const auto& v : list) {
        const QJsonObject d = v.toObject();
        byGuid.insert(d.value("guid").toString(), d);
        if (d.value("kind").toString() == QLatin1String("plan"))
            continue; // floor plans have no marker
        Viewport::Annotation m{d.value("guid").toString(), d.value("kind").toString(), d.value("name").toString(), {}};
        QVector<QPointF> path;
        for (const auto& p : d.value("points").toArray())
            path << QPointF(p.toArray().at(0).toDouble(), p.toArray().at(1).toDouble());
        QVector<double> bulges;
        for (const auto& b : d.value("bulges").toArray())
            bulges << b.toDouble();
        m.points = path;
        if (path.size() >= 2)
            m.curves << markerOutline(path, bulges); // D110: the arc, not just its chord
        const QJsonArray look = d.value("look").toArray();
        m.points << QPointF(look.at(0).toDouble(), look.at(1).toDouble());
        markers << m;
    }
    // D98: a worksheet is not the building: no section or elevation markers on it
    m_viewport->setDrawingMarkers(m_levels->activeIsWorksheet() ? QVector<Viewport::Annotation>() : markers,
        m_levels->activeElevation());
    for (const QString& key : m_dock->viewKeys()) {
        auto* view = qobject_cast<DrawingView*>(m_dock->view(key));
        if (!view || view->guid().startsWith(QLatin1String("sheet:")))
            continue; // sheets are refreshed by refreshSheets()
        const auto it = byGuid.constFind(view->guid());
        if (it == byGuid.constEnd()) { // deleted (or undone): its tab goes too
            closeView(key);
            continue;
        }
        m_dock->setTitle(key, it->value("name").toString());
        view->setStale(it->value("stale").toBool());
        // D393: sections and elevations can be drawn on, and show what was drawn as it is now.
        const QString kind = it->value("kind").toString();
        view->setDrawable(kind == QLatin1String("section") || kind == QLatin1String("elevation") || kind == QLatin1String("3d"));
        if (const QString drawn = it->value("drawn").toString(); !view->isStale() && view->hasDrawing() && drawn != view->drawnKey())
            redrawView(view, drawn);
    }
}

bool MainWindow::openDrawing(const QString& guid)
{
    if (m_drawingViews.contains(guid)) {
        m_dock->raise(guid);
        return true;
    }
    QString name;
    for (const auto& v : bridge("drawings").value("drawings").toArray())
        if (v.toObject().value("guid").toString() == guid)
            name = v.toObject().value("name").toString();
    if (name.isEmpty())
        return false;
    auto* view = new DrawingView(guid);
    connect(view, &DrawingView::regenerateRequested, this, &MainWindow::regenerateDrawing);
    connectDrawingDraft(view); // D393
    m_drawingViews.insert(guid, view);
    view->setStale(true);
    m_dock->addView(guid, name, view, true, newViewPlacement());
    m_dock->raise(guid); // brings it up to date (activateView)
    if (!m_generating.contains(guid) && !view->hasDrawing())
        regenerateDrawing(guid);
    return true;
}

void MainWindow::showModelTab()
{
    m_dock->raise(QStringLiteral("3d"));
}

QString MainWindow::currentViewKey() const
{
    return m_dock->current();
}

bool MainWindow::currentViewShowsCutSlider() const
{
    ViewHost* host = m_hosts.value(m_dock->current());
    return host && host->showsCutColumn();
}

void MainWindow::activateView(const QString& key)
{
    if (auto* view = qobject_cast<DrawingView*>(m_dock->view(key))) {
        if (m_viewport && m_viewport->isWalkMode())
            m_viewport->setWalkMode(false); // walk belongs to the view that started it
        m_status->setZoom(-1); // drawings show their own zoom
        setTool(Tool::None); // a tool doesn't carry over to another view
        if (view->isStale() || !view->hasDrawing())
            regenerateDrawing(view->guid()); // a drawing brought to the front is brought up to date
        return;
    }
    ViewHost* host = m_hosts.value(key);
    if (!host)
        return;
    const bool switched = host->viewport() != m_viewport;
    if (switched) {
        if (m_viewport && m_viewport->isWalkMode())
            m_viewport->setWalkMode(false);
        setTool(Tool::None); // a tool doesn't carry over to another view
        m_viewport = host->viewport();
        const CutSettings cut = m_cuts.value(m_viewport); // this view's own cuts into the controls
        const QSignalBlocker b1(m_planCut), b2(m_sectionBox), b3(m_cutHeight), b4(m_cutSlider);
        m_planCut->setChecked(cut.planCut);
        const bool hasBox = std::any_of(cut.planes.cbegin(), cut.planes.cend(), isSectionBoxPlane);
        m_sectionBox->setChecked(hasBox);
        m_cutHeight->setValue(cut.height);
    }
    // D91: a plan tab has no cut slider; the 3D tab keeps it.
    host->adoptChrome(m_toolOptions, host->storey().isEmpty() ? m_cutColumn : nullptr);
    m_status->setZoom(m_viewport->zoomPercent());
    if (!host->storey().isEmpty() && host->storey() != m_levels->activeStorey())
        m_levels->setActive(host->storey()); // a plan tab's level is the active level
    if (switched) {
        updateCutSliderRange();
        m_cutLabel->setText(formatLength(m_cutHeight->value()));
        if (!m_viewport->isSketchView()) {
            loadViewWorkPlane(host->storey());
            m_viewport->setWorkPlaneZ(workPlaneZ());
            m_viewport->setPlanRotation(workPlaneAngle());
            m_viewport->setWorkPlaneNormal(workPlaneNormal());
        }
        applyCuts();
        refreshAnnotations(); // this view's level notes, grid and markers
        refreshNorthArrow();  // D92: the plan north indicator
        refreshDrawings();
        refreshSnapData();
    }
}

void MainWindow::activateElement(const QString& guid)
{
    if (guid.startsWith(QLatin1String("sheet:"))) { // D163: a sheet row in the navigator
        openSheet(guid.mid(6));
        return;
    }
    if (m_tree->ifcTypeOf(guid) == QLatin1String("IfcBuildingStorey")) {
        openPlanTab(guid);
        return;
    }
    m_viewport->selectGuids({guid});
    m_tree->selectGuids({guid});
    setSelection({guid});
    m_dock->raisePanel(QStringLiteral("properties")); // slides out if auto-hidden, raised if floating
}

void MainWindow::onEachView(const std::function<void(Viewport*)>& connect)
{
    m_viewConnectors << connect;
    for (ViewHost* h : std::as_const(m_hosts))
        connect(h->viewport());
}

Viewport* MainWindow::modelView() const
{
    return m_hosts.value(QStringLiteral("3d"))->viewport();
}

namespace {

// Imported IFCs often have storeys with no Name (a Revit "Level 1" is not always exported). The level
// list and the plan tabs still need a label: number the unnamed building levels by elevation, so
// "Level 1 plan" works where the model itself says nothing.
QString storeyLabel(const QJsonObject& storey, int levelNumber)
{
    const QString name = storey.value("name").toString().trimmed();
    if (!name.isEmpty())
        return name;
    if (storey.value("model").toBool())
        return MainWindow::tr("Model");
    if (storey.value("worksheet").toBool())
        return MainWindow::tr("Worksheet");
    return MainWindow::tr("Level %1").arg(qMax(1, levelNumber));
}

} // namespace

Viewport* MainWindow::openPlanTab(const QString& storey)
{
    const QString key = QStringLiteral("plan:") + storey;
    if (ViewHost* host = m_hosts.value(key)) {
        m_dock->raise(key);
        return host->viewport();
    }
    double elevation = 0.0;
    QString name;
    bool found = false;
    int levelNumber = 0;
    for (const auto& v : bridge("storeys").value("storeys").toArray()) {
        const QJsonObject s = v.toObject();
        if (!s.value("model").toBool() && !s.value("worksheet").toBool())
            ++levelNumber;
        if (s.value("guid").toString() != storey)
            continue;
        elevation = s.value("elevation").toDouble();
        name = storeyLabel(s, levelNumber);
        found = true;
        break;
    }
    if (!found)
        return nullptr; // not a level of this model
    auto* view = new Viewport(m_scene);
    view->setSelectThrough(modelView()->selectThrough());
    auto* host = new ViewHost(view);
    host->setStorey(storey);
    m_hosts.insert(key, host);
    for (const auto& c : std::as_const(m_viewConnectors))
        c(view);
    QJsonObject sketchPlane;
    for (const QJsonValue& v : bridge("sketches").value("sketches").toArray())
        if (v.toObject().value("guid").toString() == storey)
            sketchPlane = v.toObject().value("plane").toObject();
    const QJsonArray normal = sketchPlane.value("normal").toArray();
    const bool tilted = normal.size() == 3 && std::abs(normal.at(2).toDouble()) < 0.99;
    if (tilted) {
        const QJsonArray origin = sketchPlane.value("origin").toArray();
        const QJsonArray x = sketchPlane.value("x").toArray();
        const QJsonArray y = sketchPlane.value("y").toArray();
        if (origin.size() == 3 && x.size() == 3 && y.size() == 3) {
            view->setSketchPlane(gp_Pnt(origin.at(0).toDouble(), origin.at(1).toDouble(), origin.at(2).toDouble()),
                                 gp_Dir(x.at(0).toDouble(), x.at(1).toDouble(), x.at(2).toDouble()),
                                 gp_Dir(y.at(0).toDouble(), y.at(1).toDouble(), y.at(2).toDouble()),
                                 gp_Dir(normal.at(0).toDouble(), normal.at(1).toDouble(), normal.at(2).toDouble()));
        } else {
            view->setPlanView(elevation);
        }
    } else {
        view->setPlanView(elevation);
    }
    CutSettings cut;
    cut.planCut = !tilted; // a sketch on a face has no horizontal plan cut
    cut.height = planCutForLevel(storey); // D91: the level's own slice, else the project setting
    m_cuts.insert(view, cut);
    // The cut fill (poché) is built synchronously on a medium model: say what is happening instead of
    // leaving the window looking dead. The first painted frame closes the notice (or the timeout).
    if (!m_quiet && m_viewport->elementCount() > 5000) {
        auto* progress = new QProgressDialog(tr("Preparing the plan view..."), QString(), 0, 0, this);
        progress->setWindowTitle(tr("Plan view"));
        progress->setWindowModality(Qt::ApplicationModal);
        progress->setCancelButton(nullptr);
        progress->setMinimumDuration(0);
        progress->setMinimumWidth(420);
        progress->setAttribute(Qt::WA_DeleteOnClose);
        progress->show();
        QApplication::processEvents(QEventLoop::ExcludeUserInputEvents); // paint it before the wait
        connect(view, &Viewport::painted, progress, [progress] { progress->close(); });
        QTimer::singleShot(120000, progress, [progress] { progress->close(); }); // never leave it up
    }
    m_dock->addView(key, tr("%1 plan").arg(name), host, true, newViewPlacement());
    m_dock->raise(key); // activateView(): the level, the cut, the chrome, the annotations
    refreshAnnotations(); // a sketch view is new: its plane drawing has to be shown now
    if (!tilted)
        view->fitModel(); // the tab has its size now: frame the model, not the plan's unbounded grid
    return view;
}

void MainWindow::splitView()
{
    const QString sourceKey = currentViewKey();
    ViewHost* source = m_hosts.value(sourceKey);
    if (!source)
        return; // a drawing or sheet has no 3D/plan viewport to split
    QString base = source->storey().isEmpty() ? QStringLiteral("3d:split")
                                              : QStringLiteral("plan:") + source->storey() + QStringLiteral(":split");
    int n = 2;
    while (m_hosts.contains(QStringLiteral("%1%2").arg(base).arg(n)))
        ++n;
    const QString key = QStringLiteral("%1%2").arg(base).arg(n);
    auto* view = new Viewport(m_scene);
    view->setSelectThrough(source->viewport()->selectThrough());
    auto* host = new ViewHost(view);
    host->setStorey(source->storey());
    m_hosts.insert(key, host);
    for (const auto& c : std::as_const(m_viewConnectors))
        c(view);
    if (source->storey().isEmpty()) {
        const Handle(Graphic3d_Camera) cam = source->viewport()->view()->Camera();
        view->setCamera(cam->Eye(), cam->Center(), cam->Up(), !cam->IsOrthographic(),
                        cam->FOVy(), cam->Scale());
    } else {
        view->setPlanView(source->viewport()->planElevation());
    }
    m_cuts.insert(view, m_cuts.value(source->viewport()));
    m_dock->addViewBeside(key, tr("Split view %1").arg(n), host, true, sourceKey);
    m_dock->raise(key);
}

void MainWindow::closePlanTabs(const QStringList& keep)
{
    for (const QString& key : m_hosts.keys())
        if (key.startsWith(QLatin1String("plan:")) && !keep.contains(key))
            closeView(key);
}

void MainWindow::closeView(const QString& key)
{
    if (key == QLatin1String("3d"))
        return; // the 3D tab stays
    if (auto* view = qobject_cast<DrawingView*>(m_dock->view(key))) {
        if (view->isAncestorOf(m_toolOptions)) { // D393: the strip outlives the drawing that shows it
            setTool(Tool::None);
            m_hosts.value(QStringLiteral("3d"))->adoptChrome(m_toolOptions, nullptr);
        }
        m_drawingViews.remove(view->guid());
    }
    if (ViewHost* host = m_hosts.value(key)) { // a plan tab
        if (host->viewport() == m_viewport)
            m_dock->raise(QStringLiteral("3d")); // the 3D tab takes over (and the tool stops)
        m_cuts.remove(host->viewport());
        m_hosts.remove(key);
        // The view goes now, while the scene it is part of exists; the dock deletes the tab later.
        delete host->viewport();
    }
    m_dock->removeView(key);
}

void MainWindow::regenerateDrawing(const QString& guid)
{
    DrawingView* view = m_drawingViews.value(guid);
    if (!view)
        return;
    if (m_generating.contains(guid)) {
        m_generateAgain.insert(guid); // the model changed while generating: once more when done
        return;
    }
    m_generating.insert(guid);
    view->setBusy(true);
    // Only the elements the drawing can see go to the serializer: hidden-line removal grows with
    // everything behind the cut (spike S6: an elevation 52 s with all elements, 3.4 s with the
    // visible ones). The 3D view renders that set here, on the GUI thread; without a view (tests,
    // headless) every element goes.
    QString include;
    QStringList planGuids, viewGuids;
    QVector<Viewport::FoldStrip> foldedStrips; // D110: a bent or curved marker
    double planCutZ = 0, planFloorZ = 0;
    gp_Ax2 viewAxes;
    std::optional<gp_Pln> sectionPlane;
    // Frame the building, not the whole georeferenced site (hundreds of metres across): the site's
    // extent would make every drawing a speck on a huge sheet and its visible pass select nothing.
    // The box comes from the meshes of the building's elements: exact, where the placements Python
    // has stop at the highest storey's floor (a roof and the gables were cut off the drawing). The
    // placement box and then the whole model are the fallbacks.
    Bnd_Box bounds = m_viewport->boundsOf({});
    {
        const QJsonObject b = bridge("drawing_bounds");
        QStringList inside;
        for (const auto& g : b.value("guids").toArray())
            inside << g.toString();
        const Bnd_Box meshes = m_viewport->buildingBounds(inside);
        const QJsonArray lo = b.value("lo").toArray(), hi = b.value("hi").toArray();
        if (!meshes.IsVoid()) {
            bounds = meshes;
        } else if (lo.size() == 3 && hi.size() == 3) {
            Bnd_Box box;
            box.Add(gp_Pnt(lo.at(0).toDouble(), lo.at(1).toDouble(), lo.at(2).toDouble()));
            box.Add(gp_Pnt(hi.at(0).toDouble(), hi.at(1).toDouble(), hi.at(2).toDouble()));
            if (!box.IsVoid())
                bounds = box;
        }
    }
    QElapsedTimer includeTimer;
    includeTimer.start();
    for (const auto& v : bridge("drawings").value("drawings").toArray()) {
        const QJsonObject d = v.toObject();
        if (d.value("guid").toString() != guid)
            continue;
        if (bounds.IsVoid())
            break;
        if (d.value("kind").toString() == QLatin1String("plan")) {
            // A floor plan: everything the top-down camera sees below its cut. The plan is drawn from
            // the meshes (planGeometry) instead of the serializer's hidden-line pass, which is far too
            // slow on a detailed storey (measured ~0.5-1.5 s per element).
            const double elevation = d.value("elevation").toDouble();
            const double cut = d.value("cut").toDouble(1.10);
            // D91: Revit's view range, plus any object whose own depth below reaches further.
            const QJsonObject visible = bridge("visible_on", {d.value("storey").toString()});
            double below = std::max(d.value("view_depth").toDouble(0.5), visible.value("max_depth").toDouble(0.0));
            const auto seen = m_viewport->visibleFromPlan(bounds, elevation, cut, below);
            if (seen) {
                QSet<QString> allowed;
                for (const auto& g : visible.value("guids").toArray())
                    allowed.insert(g.toString());
                for (const QString& g : *seen)
                    if (allowed.isEmpty() || allowed.contains(g))
                        planGuids << g;
                planGuids.sort();
                include = QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(planGuids)).toJson(QJsonDocument::Compact));
            }
            planCutZ = elevation + cut;
            planFloorZ = elevation - below;
            break;
        }
        if (d.value("kind").toString() == QLatin1String("3d")) {
            // D137: a 3D document is an orthographic axonometric: the stored look direction and screen
            // up define the camera; every building element takes part in the hidden-line pass.
            const QJsonArray dir = d.value("direction").toArray(), upv = d.value("up").toArray();
            if (dir.size() != 3 || upv.size() != 3)
                break;
            const gp_Dir forward(dir.at(0).toDouble(), dir.at(1).toDouble(), dir.at(2).toDouble());
            const gp_Dir screenUp(upv.at(0).toDouble(), upv.at(1).toDouble(), upv.at(2).toDouble());
            double x0, y0, z0, x1, y1, z1;
            bounds.Get(x0, y0, z0, x1, y1, z1);
            gp_Vec right = gp_Vec(forward).Crossed(gp_Vec(screenUp));
            if (right.Magnitude() < 1e-9)
                right = gp_Vec(1, 0, 0);
            viewAxes = gp_Ax2(gp_Pnt((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2),
                              gp_Dir(-forward.X(), -forward.Y(), -forward.Z()), gp_Dir(right));
            for (const auto& g : bridge("drawing_bounds").value("guids").toArray())
                viewGuids << g.toString();
            viewGuids.sort();
            include = QString::fromUtf8(
                QJsonDocument(QJsonArray::fromStringList(viewGuids)).toJson(QJsonDocument::Compact));
            break;
        }
        double x0, y0, z0, x1, y1, z1;
        bounds.Get(x0, y0, z0, x1, y1, z1);
        auto pt = [](const QJsonValue& p) { return QPointF(p.toArray().at(0).toDouble(), p.toArray().at(1).toDouble()); };
        const double depth = d.value("depth").isNull() ? -1.0 : d.value("depth").toDouble();
        QPointF a, b, lk;
        const QString side = d.value("side").toString();
        if (d.value("auto").toBool() && !side.isEmpty()) {
            // A template elevation follows the building's bounds (D61): place its line outside them.
            const double gap = 3.0;
            if (side == QLatin1String("north")) {
                a = QPointF(x1 + gap, y1 + gap); b = QPointF(x0 - gap, y1 + gap); lk = QPointF((x0 + x1) / 2, y0);
            } else if (side == QLatin1String("south")) {
                a = QPointF(x0 - gap, y0 - gap); b = QPointF(x1 + gap, y0 - gap); lk = QPointF((x0 + x1) / 2, y1);
            } else if (side == QLatin1String("east")) {
                a = QPointF(x1 + gap, y0 - gap); b = QPointF(x1 + gap, y1 + gap); lk = QPointF(x0, (y0 + y1) / 2);
            } else { // west
                a = QPointF(x0 - gap, y1 + gap); b = QPointF(x0 - gap, y0 - gap); lk = QPointF(x1, (y0 + y1) / 2);
            }
        } else {
            const QJsonArray pts = d.value("points").toArray(), look = d.value("look").toArray();
            if (pts.size() < 2 || look.size() != 2)
                break;
            a = pt(pts.at(0)); b = pt(pts.at(1)); lk = QPointF(look.at(0).toDouble(), look.at(1).toDouble());
        }
        // The drawing camera (drawgen.camera): X is the drawing's right, Y is up, it looks along -Z.
        const QJsonArray ptsArray = d.value("points").toArray();
        QVector<QPointF> path;
        for (const auto& p : ptsArray)
            path << QPointF(p.toArray().at(0).toDouble(), p.toArray().at(1).toDouble());
        QVector<double> bulges;
        for (const auto& b : d.value("bulges").toArray())
            bulges << b.toDouble();
        if (d.value("auto").toBool() && !d.value("side").toString().isEmpty()) {
            // D61: a template elevation follows the building's current bounds, not the points it had
            // when it was last generated.
            path = {a, b};
            bulges.clear();
        }
        const double tilt = d.value("tilt").toDouble(0.0);
        const double base = d.value("base").toDouble(0.0);
        const bool curved = std::any_of(bulges.begin(), bulges.end(), [](double b) { return std::abs(b) > 1e-9; });
        if (path.size() < 2)
            break;
        const double dx = path[1].x() - path[0].x(), dy = path[1].y() - path[0].y(), len = std::hypot(dx, dy);
        if (len > 1e-6 && !curved && path.size() == 2) {
            double nx = -dy / len, ny = dx / len;
            if ((lk.x() - path[0].x()) * nx + (lk.y() - path[0].y()) * ny < 0) {
                nx = -nx;
                ny = -ny;
            }
            const double zc0 = z0 - 1.0, zc1 = z1 + 1.0;
            // D110: an oblique section tilts its cut plane about the line; the camera looks square
            // at that plane (from below when the normal points up).
            const double rad = tilt * M_PI / 180.0;
            const double upZ = (dx * ny - dy * nx) / len; // direction x n_h
            const gp_Dir n3(nx * std::cos(rad), ny * std::cos(rad), upZ * std::sin(rad));
            viewAxes = gp_Ax2(gp_Pnt((path[0].x() + path[1].x()) / 2, (path[0].y() + path[1].y()) / 2,
                                 (zc0 + zc1) / 2),
                gp_Dir(-n3.X(), -n3.Y(), -n3.Z()), gp_Dir(ny, -nx, 0));
            if (d.value("kind").toString() == QLatin1String("section"))
                sectionPlane = gp_Pln(gp_Pnt(path[0].x(), path[0].y(), base), n3);
            if (std::abs(tilt) > 1e-9) {
                // A tilted cut sees above the line too: keep every building element for the pass.
                viewGuids.clear();
                for (const auto& g : bridge("drawing_bounds").value("guids").toArray())
                    viewGuids << g.toString();
                viewGuids.sort();
                include = QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(viewGuids)).toJson(QJsonDocument::Compact));
            } else {
                const auto seen = m_viewport->visibleFrom(path[0], path[1], lk, z0 - 1.0, z1 + 1.0, depth);
                if (seen) {
                    viewGuids = QStringList(seen->begin(), seen->end());
                    viewGuids.sort(); // a stable list keeps the drawing cache useful
                    include = QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(viewGuids)).toJson(QJsonDocument::Compact));
                }
            }
        } else if (len > 1e-6) {
            // D110: a bent or curved marker is unfolded strip by strip. Each strip keeps the side it
            // looks at (the first one sets it, the others stay continuous around the bend).
            const QVector<MarkerSegment> segments = markerSegments(path, bulges);
            double prevNx = 0, prevNy = 0;
            for (int i = 0; i < segments.size(); ++i) {
                const QPointF segDir = segments[i].b - segments[i].a;
                const double segLen = std::hypot(segDir.x(), segDir.y());
                if (segLen < 1e-6)
                    continue;
                const QPointF dir = segDir / segLen;
                QPointF nh(-dir.y(), dir.x());
                if (i == 0) {
                    if (QPointF::dotProduct(lk - segments[i].a, nh) < 0)
                        nh = -nh;
                } else if (QPointF::dotProduct(nh, QPointF(prevNx, prevNy)) < 0) {
                    nh = -nh;
                }
                prevNx = nh.x();
                prevNy = nh.y();
                const double rad = tilt * M_PI / 180.0;
                const double upZ = dir.x() * nh.y() - dir.y() * nh.x(); // direction x n_h
                const gp_Dir n3(nh.x() * std::cos(rad), nh.y() * std::cos(rad), upZ * std::sin(rad));
                const gp_Pnt mid((segments[i].a.x() + segments[i].b.x()) / 2,
                    (segments[i].a.y() + segments[i].b.y()) / 2, (z0 + z1) / 2);
                Viewport::FoldStrip strip;
                strip.view = gp_Ax2(mid, gp_Dir(-n3.X(), -n3.Y(), -n3.Z()), gp_Dir(nh.y(), -nh.x(), 0));
                strip.cut = gp_Pln(gp_Pnt(segments[i].a.x(), segments[i].a.y(), base), n3);
                strip.width = segLen;
                strip.section = d.value("kind").toString() == QLatin1String("section");
                foldedStrips << strip;
            }
            if (!foldedStrips.isEmpty()) {
                QSet<QString> seenAll;
                if (std::abs(tilt) > 1e-9) {
                    for (const auto& g : bridge("drawing_bounds").value("guids").toArray())
                        seenAll.insert(g.toString());
                } else {
                    double prevNx = 0, prevNy = 0;
                    for (int i = 0; i < segments.size(); ++i) {
                        const auto& s = segments[i];
                        const QPointF sd = s.b - s.a;
                        const double sl = std::hypot(sd.x(), sd.y());
                        if (sl < 1e-6)
                            continue;
                        QPointF nh(-sd.y() / sl, sd.x() / sl);
                        if (i == 0) {
                            if (QPointF::dotProduct(lk - s.a, nh) < 0)
                                nh = -nh;
                        } else if (QPointF::dotProduct(nh, QPointF(prevNx, prevNy)) < 0) {
                            nh = -nh;
                        }
                        prevNx = nh.x();
                        prevNy = nh.y();
                        if (const auto seen = m_viewport->visibleFrom(s.a, s.b, s.a + nh, z0 - 1.0, z1 + 1.0, depth))
                            seenAll.unite(*seen);
                    }
                }
                viewGuids = QStringList(seenAll.begin(), seenAll.end());
                viewGuids.sort();
                include = QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(viewGuids)).toJson(QJsonDocument::Compact));
            }
        }
        break;
    }
    m_lastIncludeMs = double(includeTimer.nsecsElapsed()) / 1e6;
    m_lastDrawingVisible = include.isEmpty() ? -1 : int(QJsonDocument::fromJson(include.toUtf8()).array().size());
    // Plans and views (sections/elevations) are drawn from the meshes here; only an empty visible set
    // falls back to the serializer.
    QString geometry;
    QString mode;
    if (!planGuids.isEmpty()) {
        mode = QStringLiteral("plan");
        geometry = QString::fromUtf8(QJsonDocument(m_viewport->planGeometry(planGuids, planCutZ, planFloorZ))
                                         .toJson(QJsonDocument::Compact));
    } else if (!foldedStrips.isEmpty() && !viewGuids.isEmpty()) {
        mode = QStringLiteral("view");
        geometry = QString::fromUtf8(QJsonDocument(m_viewport->viewGeometryFolded(viewGuids, foldedStrips, bounds))
                                         .toJson(QJsonDocument::Compact));
    } else if (!viewGuids.isEmpty()) {
        mode = QStringLiteral("view");
        geometry = QString::fromUtf8(QJsonDocument(m_viewport->viewGeometry(viewGuids, viewAxes,
                                         sectionPlane ? &*sectionPlane : nullptr, bounds)).toJson(QJsonDocument::Compact));
    }
    // The bridge snapshots the model and runs IfcOpenShell's serializer in a child process, which
    // can take seconds on real files (spike S6); waiting for it here would freeze the window.
    QPointer<MainWindow> self(this);
    QThread* worker = QThread::create([self, guid, include, geometry, mode] {
        QString error;
        const bool sheet = guid.startsWith(QLatin1String("sheet:"));
        const QString fn = mode == QLatin1String("plan") ? QStringLiteral("generate_plan_drawing")
            : mode == QLatin1String("view")               ? QStringLiteral("generate_view_drawing")
                                                          : QStringLiteral("generate_drawing");
        const QJsonObject result = sheet
            ? PythonEngine::instance().callJson("sheet_svg", {guid.mid(6)}, &error).object()
            : !geometry.isEmpty()
                  ? PythonEngine::instance().callJson(fn.toUtf8().constData(), {guid, geometry}, &error).object()
                  : PythonEngine::instance().callJson("generate_drawing", {guid, include}, &error).object();
        if (self)
            QMetaObject::invokeMethod(self, [self, guid, result, error] {
                if (self)
                    self->onDrawingGenerated(guid, result, error);
            }, Qt::QueuedConnection);
    });
    m_drawingThreads << worker;
    connect(worker, &QThread::finished, this, [this, worker] {
        m_drawingThreads.removeAll(worker);
        worker->deleteLater();
    });
    worker->start();
}

void MainWindow::onDrawingGenerated(const QString& guid, const QJsonObject& result, const QString& error)
{
    m_generating.remove(guid);
    DrawingView* view = m_drawingViews.value(guid);
    if (!view)
        return; // its tab was closed meanwhile
    view->setBusy(false);
    if (!error.isEmpty() || !result.value("ok").toBool()) {
        m_status->showMessage(tr("Could not generate the drawing: %1").arg(error.isEmpty() ? result.value("error").toString() : error));
        return;
    }
    view->setSvg(result.value("svg").toString().toUtf8());
    view->setDrawnKey(QString()); // D393: refreshDrawings puts on it what was drawn meanwhile
    if (guid.startsWith(QLatin1String("sheet:"))) {
        refreshSheets(false); // the drawings' places, for dragging
        view->setStale(false);
        if (m_generateAgain.remove(guid) && m_dock->current() == guid)
            regenerateDrawing(guid);
        return;
    }
    refreshDrawings(); // stale again if the model changed while it was generated
    if (m_generateAgain.remove(guid) && view->isStale() && m_dock->current() == guid)
        regenerateDrawing(guid);
}

// ---------------------------------------------------------------- sheets (Slice 16)

QString MainWindow::addSheet(const QString& paper, const QString& title)
{
    const QJsonObject r = bridge("add_sheet", {paper, title});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not add it: %1").arg(r.value("error").toString()));
        return QString();
    }
    afterEdit(r);
    return r.value("number").toString();
}

bool MainWindow::placeOnSheet(const QString& number, const QString& drawingGuid, int scale)
{
    m_status->showMessage(tr("Placing the drawing..."));
    const QJsonObject r = bridge("place_drawing", {number, drawingGuid, QStringLiteral("-1"), QStringLiteral("-1"),
        QString::number(scale > 0 ? scale : 100)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not place it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    openSheet(number);
    return true;
}

void MainWindow::placeDrawingDialog(const QString& number)
{
    if (number.isEmpty())
        return;
    QSet<QString> placed;
    for (const auto& value : bridge("sheets").value("sheets").toArray()) {
        const QJsonObject sheet = value.toObject();
        if (sheet.value("number").toString() != number)
            continue;
        for (const auto& view : sheet.value("views").toArray())
            placed.insert(view.toObject().value("drawing").toString());
    }
    const QString preferred = m_drawingsPanel ? m_drawingsPanel->selectedDrawing() : QString();
    PlaceDrawingDialog dialog(bridge("drawings").value("drawings").toArray(), placed, preferred,
        m_settings.value("drawing_scale").toInt(100), this);
    if (dialog.exec() == QDialog::Accepted && !dialog.drawing().isEmpty())
        placeOnSheet(number, dialog.drawing(), dialog.scale());
}

void MainWindow::editSheet(const QString& number)
{
    QJsonObject sheet;
    for (const auto& value : bridge("sheets").value("sheets").toArray()) {
        const QJsonObject s = value.toObject();
        if (s.value("number").toString() == number) {
            sheet = s;
            break;
        }
    }
    if (sheet.isEmpty())
        return;
    SheetSettingsDialog dialog(sheet, this);
    connect(&dialog, &SheetSettingsDialog::titleBlockRequested, this,
        [this, number, &dialog] { editTitleBlock(number, &dialog); });
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject changes = dialog.changes();
    for (const char* key : {"title", "number", "paper", "background"})
        if (changes.value(QLatin1String(key)) == sheet.value(QLatin1String(key)))
            changes.remove(QLatin1String(key));
    if (changes.isEmpty())
        return;
    const bool wasOpen = m_dock->viewKeys().contains(QStringLiteral("sheet:") + number);
    const QJsonObject r = bridge("update_sheet", {number,
        QString::fromUtf8(QJsonDocument(changes).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not change the sheet"), r.value("error").toString());
        return;
    }
    const QString newNumber = r.value("number").toString(number);
    afterEdit(r);
    refreshSheets(true);
    if (wasOpen && newNumber != number)
        openSheet(newNumber); // the tab key carried the old number, so refreshSheets closed it
}

void MainWindow::editPlacedDrawing(const QString& number, const QString& drawingGuid)
{
    QJsonObject view;
    for (const auto& value : bridge("sheets").value("sheets").toArray()) {
        const QJsonObject sheet = value.toObject();
        if (sheet.value("number").toString() != number)
            continue;
        for (const auto& v : sheet.value("views").toArray())
            if (v.toObject().value("drawing").toString() == drawingGuid) {
                view = v.toObject();
                break;
            }
    }
    if (view.isEmpty())
        return;
    PlacedDrawingDialog dialog(view.value("name").toString(), view.value("scale").toInt(100),
        view.value("x").toDouble(), view.value("y").toDouble(), this);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject changes;
    if (dialog.title() != view.value("name").toString())
        changes.insert(QStringLiteral("title"), dialog.title());
    if (dialog.scale() != view.value("scale").toInt(100))
        changes.insert(QStringLiteral("scale"), dialog.scale());
    if (std::abs(dialog.x() - view.value("x").toDouble()) > 0.005)
        changes.insert(QStringLiteral("x"), dialog.x());
    if (std::abs(dialog.y() - view.value("y").toDouble()) > 0.005)
        changes.insert(QStringLiteral("y"), dialog.y());
    if (changes.isEmpty())
        return;
    const QJsonObject r = bridge("update_placed", {number, drawingGuid,
        QString::fromUtf8(QJsonDocument(changes).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not change the drawing"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    refreshSheets(true);
}

bool MainWindow::placeLegend(const QString& number)
{
    const QJsonObject r = bridge("place_legend", {number});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not place it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    openSheet(number);
    refreshSheets(true);
    return true;
}

bool MainWindow::placeSchedule(const QString& number)
{
    const QJsonArray schemes = bridge("schedule_schemes").value("schemes").toArray();
    if (schemes.isEmpty()) {
        showError(tr("Schedule"), tr("There are no schedules to place"));
        return false;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Place schedule"));
    auto* form = new QFormLayout(&dialog);
    auto* scheme = new QComboBox(&dialog);
    for (const auto& value : schemes) {
        const QJsonObject s = value.toObject();
        scheme->addItem(s.value("name").toString(), s.value("id").toString());
    }
    auto* merge = new QCheckBox(tr("Merge identical items"), &dialog);
    auto* width = new QDoubleSpinBox(&dialog);
    width->setRange(60.0, 400.0);
    width->setDecimals(1);
    width->setValue(180.0);
    width->setSuffix(tr(" mm"));
    form->addRow(tr("Schedule:"), scheme);
    form->addRow(tr("Width:"), width);
    form->addRow(merge);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return false;
    const QJsonObject r = bridge("place_schedule", {number, scheme->currentData().toString(),
        QStringLiteral("-1"), QStringLiteral("-1"), QString::number(width->value(), 'f', 1),
        merge->isChecked() ? QStringLiteral("true") : QStringLiteral("false")});
    if (!r.value("ok").toBool()) {
        showError(tr("Schedule"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    openSheet(number);
    refreshSheets(true);
    return true;
}

bool MainWindow::placeSheetList(const QString& number, const QString& kind)
{
    const char* fn = kind == QLatin1String("drawings") ? "place_drawing_list"
        : kind == QLatin1String("revisions")           ? "place_revision_list"
                                                       : "place_sheet_list";
    const QJsonObject r = bridge(fn, {number});
    if (!r.value("ok").toBool()) {
        showError(tr("List"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    openSheet(number);
    refreshSheets(true);
    return true;
}

bool MainWindow::saveTitleBlockTemplate(const QString& number)
{
    bool ok = false;
    const QString name = QInputDialog::getText(this, tr("Title block template"),
        tr("Template name:"), QLineEdit::Normal, tr("Office"), &ok);
    if (!ok || name.trimmed().isEmpty())
        return false;
    const QJsonObject r = bridge("save_title_block_template", {name.trimmed(), number});
    if (!r.value("ok").toBool()) {
        showError(tr("Title block template"), r.value("error").toString());
        return false;
    }
    m_status->showMessage(tr("Title block template saved"));
    return true;
}

bool MainWindow::applyTitleBlockTemplate(const QString& number)
{
    const QJsonArray templates = bridge("title_block_templates").value("templates").toArray();
    if (templates.isEmpty()) {
        showError(tr("Title block template"), tr("There are no title block templates yet"));
        return false;
    }
    QStringList names;
    for (const auto& value : templates) {
        const QJsonObject t = value.toObject();
        names << QStringLiteral("%1 (%2)").arg(t.value("name").toString(), t.value("paper").toString());
    }
    bool ok = false;
    const QString chosen = QInputDialog::getItem(this, tr("Apply title block template"),
        tr("Template:"), names, 0, false, &ok);
    if (!ok)
        return false;
    const int index = names.indexOf(chosen);
    if (index < 0)
        return false;
    const QJsonObject r = bridge("apply_title_block_template",
        {number, templates[index].toObject().value("id").toString()});
    if (!r.value("ok").toBool()) {
        showError(tr("Title block template"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    refreshSheets(true);
    return true;
}

bool MainWindow::openSheet(const QString& number)
{
    const QString key = QStringLiteral("sheet:") + number;
    if (m_drawingViews.contains(key)) {
        m_dock->raise(key);
        return true;
    }
    bool exists = false;
    for (const auto& v : bridge("sheets").value("sheets").toArray())
        exists = exists || v.toObject().value("number").toString() == number;
    if (!exists)
        return false;
    auto* view = new DrawingView(key);
    connect(view, &DrawingView::regenerateRequested, this, &MainWindow::regenerateDrawing);
    connect(view, &DrawingView::placedMoved, this, [this, number](const QString& drawing, QPointF topLeft) {
        const bool titleBlock = drawing == QLatin1String("titleblock");
        const bool legend = drawing.startsWith(QLatin1String("legend:"));
        const bool symbol = drawing.startsWith(QLatin1String("symbol:")); // D87
        const bool schedule = drawing.startsWith(QLatin1String("schedule:"));
        const bool list = drawing.startsWith(QLatin1String("list:"));
        const QString tableIndex = schedule ? drawing.mid(9) : list ? drawing.mid(5) : QString();
        const QJsonObject r = titleBlock
            ? bridge("move_title_block", {number, QString::number(topLeft.x(), 'f', 1), QString::number(topLeft.y(), 'f', 1)})
            : bridge(schedule ? "move_schedule" : list ? "move_list" : symbol ? "move_sheet_symbol"
                    : legend ? "move_legend" : "move_placed",
                {number, schedule || list ? tableIndex : legend || symbol ? drawing.mid(7) : drawing,
                QString::number(topLeft.x(), 'f', 1), QString::number(topLeft.y(), 'f', 1)});
        if (!r.value("ok").toBool())
            m_status->showMessage(tr("Could not move it: %1").arg(r.value("error").toString()));
        afterEdit(r);
        if (titleBlock)
            refreshSheets(true);
    });
    connect(view, &DrawingView::placedResized, this, [this, number](const QString& drawing, double widthMm) {
        if (!drawing.startsWith(QLatin1String("symbol:")))
            return;
        const QJsonObject r = bridge("set_sheet_symbol", {number, drawing.mid(7),
            QString::fromUtf8(QJsonDocument(QJsonObject{{"w", widthMm}}).toJson(QJsonDocument::Compact))});
        if (!r.value("ok").toBool())
            m_status->showMessage(tr("Could not resize it: %1").arg(r.value("error").toString()));
        afterEdit(r);
        refreshSheets(true);
    });
    connect(view, &DrawingView::placedRemoveRequested, this, [this, number](const QString& drawing) {
        if (drawing == QLatin1String("titleblock"))
            return; // the title block belongs to the sheet: it can be moved, not removed
        const bool legend = drawing.startsWith(QLatin1String("legend:"));
        const bool symbol = drawing.startsWith(QLatin1String("symbol:")); // D87
        const bool schedule = drawing.startsWith(QLatin1String("schedule:"));
        const bool list = drawing.startsWith(QLatin1String("list:"));
        const QString tableIndex = schedule ? drawing.mid(9) : list ? drawing.mid(5) : QString();
        const QJsonObject r = bridge(schedule ? "remove_schedule" : list ? "remove_list"
                : symbol ? "remove_sheet_symbol" : legend ? "remove_legend" : "remove_placed",
            {number, schedule || list ? tableIndex : legend || symbol ? drawing.mid(7) : drawing});
        if (!r.value("ok").toBool())
            m_status->showMessage(tr("Could not remove it: %1").arg(r.value("error").toString()));
        afterEdit(r);
    });
    connect(view, &DrawingView::placedSettingsRequested, this, [this, number](const QString& drawing) {
        editPlacedDrawing(number, drawing);
    });
    connect(view, &DrawingView::placedEditRequested, this, [this, number](const QString& drawing) {
        if (drawing == QLatin1String("titleblock")) {
            editTitleBlock(number);
            return;
        }
        if (!drawing.startsWith(QLatin1String("symbol:")))
            return;
        bool ok = false;
        const QString text = QInputDialog::getMultiLineText(this, tr("Edit text"), tr("Text:"), QString(), &ok);
        if (!ok)
            return;
        const QJsonObject r = bridge("set_sheet_symbol",
            {number, drawing.mid(7), QString::fromUtf8(QJsonDocument(QJsonObject{{"text", text}}).toJson(QJsonDocument::Compact))});
        if (!r.value("ok").toBool())
            m_status->showMessage(tr("Could not change it: %1").arg(r.value("error").toString()));
        afterEdit(r);
        refreshSheets(true);
    });
    m_drawingViews.insert(key, view);
    view->setStale(true);
    m_dock->addView(key, tr("Sheet %1").arg(number), view, true, newViewPlacement());
    m_dock->raise(key);
    refreshSheets(false); // the title block and whatever is already placed can be dragged at once
    if (!m_generating.contains(key) && !view->hasDrawing())
        regenerateDrawing(key);
    return true;
}

void MainWindow::refreshSheets(bool changed)
{
    const QJsonArray list = bridge("sheets").value("sheets").toArray();
    m_sheetsPanel->setSheets(list);
    m_tree->setSheets(list); // D163: the navigator lists the sheets too
    QHash<QString, QJsonObject> byNumber;
    for (const auto& v : list)
        byNumber.insert(v.toObject().value("number").toString(), v.toObject());
    for (const QString& key : m_dock->viewKeys()) {
        auto* view = qobject_cast<DrawingView*>(m_dock->view(key));
        if (!view || !view->guid().startsWith(QLatin1String("sheet:")))
            continue;
        const auto it = byNumber.constFind(view->guid().mid(6));
        if (it == byNumber.constEnd()) {
            closeView(key);
            continue;
        }
        QVector<DrawingView::Placed> placed;
        for (const auto& pv : it->value("views").toArray()) {
            const QJsonObject p = pv.toObject();
            placed.push_back({p.value("drawing").toString(),
                QRectF(p.value("x").toDouble(), p.value("y").toDouble(), p.value("w").toDouble(), p.value("h").toDouble())});
        }
        for (const auto& lv : it->value("legends").toArray()) { // D74: dragged and removed like drawings
            const QJsonObject l = lv.toObject();
            placed.push_back({QStringLiteral("legend:") + l.value("id").toString(),
                QRectF(l.value("x").toDouble(), l.value("y").toDouble(), l.value("w").toDouble(), l.value("h").toDouble())});
        }
        for (const auto& sv : it->value("symbols").toArray()) { // D87: north arrows, scale bars, clouds, texts
            const QJsonObject l = sv.toObject();
            placed.push_back({QStringLiteral("symbol:") + l.value("id").toString(),
                QRectF(l.value("x").toDouble(), l.value("y").toDouble(), l.value("w").toDouble(), l.value("h").toDouble()),
                l.value("kind").toString()});
        }
        const QJsonObject tb = it->value("title_block").toObject(); // D91: dragged and its fields edited
        if (!tb.isEmpty())
            placed.push_back({QStringLiteral("titleblock"),
                QRectF(tb.value("x").toDouble(), tb.value("y").toDouble(), tb.value("w").toDouble(), tb.value("h").toDouble()),
                QStringLiteral("titleblock")});
        const QJsonObject tables = it->value("has_tables").toBool()
            ? bridge("sheet_schedules", {it->value("number").toString()}) // schedules and lists
            : QJsonObject();
        for (const auto& sv : tables.value("schedules").toArray()) {
            const QJsonObject s = sv.toObject();
            placed.push_back({QStringLiteral("schedule:") + QString::number(s.value("index").toInt()),
                QRectF(s.value("x").toDouble(), s.value("y").toDouble(), s.value("width").toDouble(),
                    s.value("height").toDouble()),
                QStringLiteral("schedule")});
        }
        for (const auto& lv : tables.value("lists").toArray()) {
            const QJsonObject l = lv.toObject();
            placed.push_back({QStringLiteral("list:") + QString::number(l.value("index").toInt()),
                QRectF(l.value("x").toDouble(), l.value("y").toDouble(), l.value("width").toDouble(),
                    l.value("height").toDouble()),
                QStringLiteral("list")});
        }
        view->setPlaced(placed);
        m_dock->setTitle(key, tr("Sheet %1").arg(it->value("number").toString()));
        if (changed && !m_generating.contains(view->guid()) && view->hasDrawing()) {
            view->setStale(true); // the model or the sheet changed: compose it again
            if (m_dock->current() == key)
                QMetaObject::invokeMethod(this, [this, g = view->guid()] { regenerateDrawing(g); }, Qt::QueuedConnection);
        }
    }
}

bool MainWindow::exportSheet(const QString& number, const QString& path)
{
    if (path.endsWith(QLatin1String(".svg"), Qt::CaseInsensitive)) {
        const QJsonObject r = bridgeInBackground("export_sheet_svg", {number, path},
            tr("Exporting sheet %1...").arg(number));
        if (!r.value("ok").toBool())
            showError(tr("Could not export the sheet"), r.value("error").toString());
        return r.value("ok").toBool();
    }
    const QJsonObject sheet = bridgeInBackground("sheet_svg", {number},
        tr("Composing sheet %1...\nLarge sheets can take a minute.").arg(number));
    QString error;
    if (!sheet.value("ok").toBool()
        || !exportSvgToPdf(sheet.value("svg").toString().toUtf8(), sheet.value("width").toDouble(),
            sheet.value("height").toDouble(), path, &error)) {
        showError(tr("Could not export the sheet"), error.isEmpty() ? sheet.value("error").toString() : error);
        return false;
    }
    m_status->showMessage(tr("Sheet %1 exported to %2").arg(number, path));
    return true;
}

void MainWindow::exportSheetDialog(bool pdf)
{
    QString number = m_sheetsPanel->selectedSheet();
    if (auto* view = qobject_cast<DrawingView*>(m_dock->view(m_dock->current())); view && view->guid().startsWith(QLatin1String("sheet:")))
        number = view->guid().mid(6);
    if (number.isEmpty()) {
        showError(tr("No sheet"), tr("Add a sheet in the Sheets panel first."));
        return;
    }
    const QString path = QFileDialog::getSaveFileName(this, pdf ? tr("Export sheet as PDF") : tr("Export sheet as SVG"),
        number + (pdf ? QStringLiteral(".pdf") : QStringLiteral(".svg")), pdf ? tr("PDF (*.pdf)") : tr("SVG (*.svg)"));
    if (!path.isEmpty())
        exportSheet(number, path);
}

void MainWindow::exportAllSheetsDialog()
{
    const QJsonArray sheets = bridge("sheets").value("sheets").toArray();
    if (sheets.isEmpty()) {
        showError(tr("No sheets"), tr("Add a sheet in the Sheets panel first."));
        return;
    }
    const QString folderPath = QFileDialog::getExistingDirectory(this, tr("Export all sheets as PDF"));
    if (folderPath.isEmpty())
        return;
    const QDir folder(folderPath);
    QSet<QString> used;
    QStringList failed;
    int done = 0;
    for (const auto& value : sheets) {
        const QJsonObject sheet = value.toObject();
        const QString number = sheet.value("number").toString();
        const QString base = sheetFileName(number);
        QString name = base;
        for (int suffix = 2; used.contains(name.toLower()); ++suffix)
            name = QStringLiteral("%1-%2").arg(base).arg(suffix);
        used.insert(name.toLower());
        if (exportSheet(number, folder.filePath(name + QStringLiteral(".pdf"))))
            ++done;
        else
            failed << number;
    }
    if (failed.isEmpty())
        m_status->showMessage(tr("Exported %1 sheet(s) to %2").arg(done).arg(folderPath));
    else
        showError(tr("Some sheets were not exported"), failed.join(QStringLiteral(", ")));
}

void MainWindow::publishSheetSetDialog()
{
    const QJsonArray sheets = bridge("sheets").value("sheets").toArray();
    if (sheets.isEmpty()) {
        showError(tr("No sheets"), tr("Add a sheet in the Sheets panel first."));
        return;
    }
    const QJsonArray sets = bridge("sheet_sets").value("sets").toArray();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Publish sheet set"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* form = new QFormLayout();
    auto* setCombo = new QComboBox(&dialog);
    setCombo->addItem(tr("All sheets"), QString());
    for (const auto& value : sets) {
        const QJsonObject set = value.toObject();
        setCombo->addItem(set.value("name").toString(), set.value("name").toString());
    }
    auto* saveAs = new QLineEdit(&dialog);
    saveAs->setPlaceholderText(tr("save the checked sheets as a set (optional)"));
    form->addRow(tr("Set:"), setCombo);
    form->addRow(tr("Save as:"), saveAs);
    layout->addLayout(form);
    auto* list = new QListWidget(&dialog);
    for (const auto& value : sheets) {
        const QJsonObject sheet = value.toObject();
        auto* item = new QListWidgetItem(QStringLiteral("%1 — %2").arg(sheet.value("number").toString(),
            sheet.value("title").toString()), list);
        item->setData(Qt::UserRole, sheet.value("number").toString());
        item->setFlags(item->flags() | Qt::ItemIsUserCheckable);
        item->setCheckState(Qt::Checked);
    }
    layout->addWidget(list);
    auto applySet = [sets, setCombo, list] {
        const QString chosen = setCombo->currentData().toString();
        QSet<QString> wanted;
        for (const auto& value : sets) {
            const QJsonObject set = value.toObject();
            if (set.value("name").toString() == chosen)
                for (const auto& number : set.value("sheets").toArray())
                    wanted.insert(number.toString());
        }
        for (int i = 0; i < list->count(); ++i) {
            auto* item = list->item(i);
            item->setCheckState(chosen.isEmpty() || wanted.contains(item->data(Qt::UserRole).toString())
                                    ? Qt::Checked : Qt::Unchecked);
        }
    };
    connect(setCombo, &QComboBox::currentIndexChanged, &dialog, applySet);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    layout->addWidget(buttons);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QStringList numbers;
    for (int i = 0; i < list->count(); ++i)
        if (list->item(i)->checkState() == Qt::Checked)
            numbers << list->item(i)->data(Qt::UserRole).toString();
    if (numbers.isEmpty()) {
        showError(tr("Publish sheet set"), tr("Select at least one sheet."));
        return;
    }
    if (!saveAs->text().trimmed().isEmpty()) {
        const QJsonObject saved = bridge("save_sheet_set", {saveAs->text().trimmed(),
            QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(numbers)).toJson(QJsonDocument::Compact))});
        if (!saved.value("ok").toBool()) {
            showError(tr("Sheet set"), saved.value("error").toString());
            return;
        }
    }
    const QString folderPath = QFileDialog::getExistingDirectory(this, tr("Publish sheet set as PDF"));
    if (folderPath.isEmpty())
        return;
    const QDir folder(folderPath);
    QSet<QString> used;
    QStringList failed;
    int done = 0;
    for (const auto& value : sheets) {
        const QJsonObject sheet = value.toObject();
        const QString number = sheet.value("number").toString();
        if (!numbers.contains(number))
            continue;
        const QString base = sheetFileName(number);
        QString name = base;
        for (int suffix = 2; used.contains(name.toLower()); ++suffix)
            name = QStringLiteral("%1-%2").arg(base).arg(suffix);
        used.insert(name.toLower());
        if (exportSheet(number, folder.filePath(name + QStringLiteral(".pdf"))))
            ++done;
        else
            failed << number;
    }
    if (failed.isEmpty())
        m_status->showMessage(tr("Exported %1 sheet(s) to %2").arg(done).arg(folderPath));
    else
        showError(tr("Some sheets were not exported"), failed.join(QStringLiteral(", ")));
}

bool MainWindow::setProjectInfo(const QJsonObject& info)
{
    const QJsonObject r = bridge("set_project_info", {QString::fromUtf8(QJsonDocument(info).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool())
        showError(tr("Could not change the project info"), r.value("error").toString());
    afterEdit(r);
    return r.value("ok").toBool();
}

QJsonObject MainWindow::titleBlock(const QString& number)
{
    for (const auto& s : bridge("sheets").value("sheets").toArray())
        if (s.toObject().value("number").toString() == number)
            return s.toObject().value("title_block").toObject();
    return {};
}

bool MainWindow::setTitleBlock(const QString& number, const QJsonObject& changes)
{
    const QJsonObject r = bridge("set_title_block",
        {number, QString::fromUtf8(QJsonDocument(changes).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool())
        showError(tr("Could not change the title block"), r.value("error").toString());
    afterEdit(r);
    refreshSheets(true);
    return r.value("ok").toBool();
}

void MainWindow::editTitleBlock(const QString& number, QWidget* parent)
{
    const QJsonObject tb = titleBlock(number);
    if (tb.isEmpty())
        return;
    const QJsonObject values = tb.value("fields").toObject();
    QDialog dialog(parent ? parent : this);
    dialog.setWindowTitle(tr("Title block"));
    auto* form = new QFormLayout;
    QVector<QPair<QString, QLineEdit*>> fields;
    const QVector<QPair<QString, QString>> labels = {
        {QStringLiteral("project"), tr("Project:")},
        {QStringLiteral("project_number"), tr("Project number:")},
        {QStringLiteral("client"), tr("Client:")},
        {QStringLiteral("address"), tr("Address:")},
        {QStringLiteral("title"), tr("Sheet title:")},
        {QStringLiteral("sheet_number"), tr("Sheet number:")},
        {QStringLiteral("scale"), tr("Scale:")},
        {QStringLiteral("date"), tr("Date:")},
        {QStringLiteral("issued"), tr("Issued by:")},
        {QStringLiteral("revision"), tr("Revision:")},
    };
    for (const auto& [key, label] : labels) {
        auto* edit = new QLineEdit(values.value(key).toString(), &dialog);
        edit->setObjectName(QStringLiteral("titleBlockField.") + key);
        form->addRow(label, edit);
        fields.push_back({key, edit});
    }
    auto* layout = new QVBoxLayout(&dialog);
    layout->addLayout(form);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    layout->addWidget(buttons);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject edited;
    for (const auto& [key, edit] : fields)
        edited.insert(key, edit->text());
    setTitleBlock(number, QJsonObject{{QStringLiteral("fields"), edited}});
}

void MainWindow::setRoofKind(const QString& kind, double pitch)
{
    m_roofKind->setCurrentIndex(std::max(0, m_roofKind->findData(kind)));
    m_roofPitch->setValue(pitch);
}

bool MainWindow::createRoof(const QVector<QPointF>& outline)
{
    QJsonArray pts;
    for (const QPointF& p : outline)
        pts.append(QJsonArray{p.x(), p.y()});
    QString slopes;
    if (m_roofKind->currentData().toString() == QLatin1String("custom")) { // D204: one slope per edge
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Roof slopes"));
        auto* form = new QFormLayout(&dialog);
        QVector<QDoubleSpinBox*> boxes;
        for (int i = 0; i < outline.size(); ++i) {
            auto* box = new QDoubleSpinBox(&dialog);
            box->setRange(0.0, 85.0);
            box->setDecimals(0);
            box->setSuffix(QStringLiteral("°"));
            box->setValue(30.0);
            box->setSpecialValueText(tr("Gable end"));
            form->addRow(tr("Edge %1:").arg(i + 1), box);
            boxes << box;
        }
        auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
        form->addRow(buttons);
        connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
        connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
        if (dialog.exec() != QDialog::Accepted)
            return false;
        QJsonArray values;
        for (auto* box : boxes)
            values.append(box->value());
        slopes = QString::fromUtf8(QJsonDocument(values).toJson(QJsonDocument::Compact));
    }
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("create_roof", {m_levels->activeStorey(),
        QString::fromUtf8(QJsonDocument(pts).toJson(QJsonDocument::Compact)), m_roofKind->currentData().toString(),
        num(m_roofPitch->value()), QStringLiteral("0.25"), num(m_wallHeight->value()), slopes});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not create the roof: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::trimWallsToRoof(const QStringList& selection)
{
    QString roof;
    QStringList walls;
    for (const QString& g : selection) {
        const QString type = m_viewport->typeOf(g);
        if (type == QLatin1String("IfcRoof"))
            roof = g;
        else if (type.startsWith(QLatin1String("IfcWall")))
            walls << g;
    }
    if (roof.isEmpty() || walls.isEmpty()) {
        m_status->showMessage(tr("Select a roof and the walls to trim to it"));
        return false;
    }
    const QJsonObject r = bridge("attach_walls_to_roof", {roof,
        QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(walls)).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not trim the walls: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n wall(s) trimmed to the roof", nullptr, int(walls.size())));
    return true;
}

bool MainWindow::releaseWallsFromRoof(const QStringList& selection)
{
    const QJsonObject r = bridge("detach_walls_from_roof",
        {QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(selection)).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::roomAt(QPointF p, const QString& name)
{
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    QString text = name;
    if (text.isEmpty() && !m_quiet) {
        bool ok = false;
        text = QInputDialog::getText(this, tr("Room"), tr("Name:"), QLineEdit::Normal, tr("Room"), &ok);
        if (!ok)
            return false;
    }
    const QJsonObject r = bridge("create_room", {m_levels->activeStorey(), num(p.x()), num(p.y()), text});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("No room here: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("Room: click inside the walls that enclose it"));
    return true;
}

void MainWindow::roomScheduleDialog()
{
    openSchedules(QStringLiteral("rooms")); // the room schedule is one of the schedules (D77)
}

void MainWindow::roomColorsCommand()
{
    // W12.1: fill each room by its name, number or long name on plans.
    const QJsonObject scheme = bridge("color_scheme");
    if (!scheme.value("ok").toBool()) {
        showError(tr("Room colour schemes"), scheme.value("error").toString());
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Room colour schemes"));
    auto* form = new QFormLayout(&dialog);
    auto* field = new QComboBox(&dialog);
    field->setObjectName(QStringLiteral("roomColorField"));
    field->addItem(tr("Name"), QStringLiteral("name"));
    field->addItem(tr("Number"), QStringLiteral("number"));
    field->setCurrentIndex(std::max(0, field->findData(scheme.value("field").toString())));
    form->addRow(tr("Colour by:"), field);
    auto* list = new QListWidget(&dialog);
    list->setObjectName(QStringLiteral("roomColorList"));
    QHash<QString, QString> colours;
    const QJsonObject entries = scheme.value("entries").toObject();
    const QString fallback = scheme.value("default").toString();
    for (const QJsonValue& v : scheme.value("values").toArray()) {
        const QString value = v.toString();
        const QString colour = entries.value(value).toString(fallback);
        colours.insert(value, colour);
        auto* item = new QListWidgetItem(value, list);
        item->setData(Qt::UserRole, value);
        if (!colour.isEmpty())
            item->setBackground(QColor(colour));
    }
    form->addRow(tr("Values:"), list);
    auto* pick = new QPushButton(tr("Colour..."), &dialog);
    pick->setObjectName(QStringLiteral("roomColorPick"));
    form->addRow(pick);
    auto* legend = new QCheckBox(tr("Show legend"), &dialog);
    legend->setObjectName(QStringLiteral("roomColorLegend"));
    legend->setChecked(scheme.value("legend").toBool());
    form->addRow(legend);
    connect(pick, &QPushButton::clicked, &dialog, [&] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QString value = item->data(Qt::UserRole).toString();
        QColor current(colours.value(value));
        const QColor chosen = QColorDialog::getColor(current.isValid() ? current : QColor(Qt::white), &dialog);
        if (!chosen.isValid())
            return;
        colours[value] = chosen.name();
        item->setBackground(chosen);
    });
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject entriesOut;
    for (auto it = colours.constBegin(); it != colours.constEnd(); ++it)
        if (!it.value().isEmpty())
            entriesOut.insert(it.key(), it.value());
    const QJsonObject r = bridge("set_color_scheme", {QString::fromUtf8(QJsonDocument(
        QJsonObject{{"field", field->currentData().toString()}, {"entries", entriesOut},
                    {"legend", legend->isChecked()},
                    {"legend_title", scheme.value("legend_title").toString()}})
        .toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Room colour schemes"), r.value("error").toString());
        return;
    }
    m_settings = r.value("settings").toObject();
    setWindowModified(isDirty());
    refreshDrawings();
    m_status->showMessage(tr("Room colours updated"));
}

void MainWindow::keySchedulesCommand()
{
    // W5.4: named keys that assign shared property values to selected elements.
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Key schedules"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* lists = new QHBoxLayout;
    auto* schedules = new QListWidget(&dialog);
    schedules->setObjectName(QStringLiteral("keyScheduleList"));
    auto* keys = new QListWidget(&dialog);
    keys->setObjectName(QStringLiteral("keyList"));
    lists->addWidget(schedules);
    lists->addWidget(keys);
    layout->addLayout(lists);
    QJsonObject table = bridge("key_schedules").value("schedules").toObject();
    auto load = [&] {
        table = bridge("key_schedules").value("schedules").toObject();
        schedules->clear();
        for (auto it = table.begin(); it != table.end(); ++it) {
            auto* item = new QListWidgetItem(it.value().toObject().value("name").toString(), schedules);
            item->setData(Qt::UserRole, it.key());
        }
        if (schedules->count() > 0)
            schedules->setCurrentRow(0);
    };
    auto fillKeys = [&] {
        keys->clear();
        QListWidgetItem* current = schedules->currentItem();
        if (current == nullptr)
            return;
        const QJsonObject keyTable = table.value(current->data(Qt::UserRole).toString())
            .toObject().value("keys").toObject();
        for (auto it = keyTable.begin(); it != keyTable.end(); ++it)
            new QListWidgetItem(it.key(), keys);
    };
    load();
    fillKeys();
    connect(schedules, &QListWidget::currentRowChanged, &dialog, [fillKeys](int) { fillKeys(); });
    auto* row = new QHBoxLayout;
    auto* add = new QPushButton(tr("New key..."), &dialog);
    add->setObjectName(QStringLiteral("keyNew"));
    auto* remove = new QPushButton(tr("Delete key"), &dialog);
    remove->setObjectName(QStringLiteral("keyDelete"));
    auto* apply = new QPushButton(tr("Apply to selection"), &dialog);
    apply->setObjectName(QStringLiteral("keyApply"));
    row->addWidget(add);
    row->addWidget(remove);
    row->addWidget(apply);
    layout->addLayout(row);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    layout->addWidget(buttons);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(add, &QPushButton::clicked, &dialog, [&] {
        QDialog editor(&dialog);
        editor.setWindowTitle(tr("New key"));
        auto* form = new QFormLayout(&editor);
        auto* scheduleName = new QLineEdit(schedules->currentItem() ? schedules->currentItem()->text()
                                                                     : tr("Keys"), &editor);
        auto* keyName = new QLineEdit(&editor);
        keyName->setObjectName(QStringLiteral("keyName"));
        auto* values = new QPlainTextEdit(&editor);
        values->setObjectName(QStringLiteral("keyValues"));
        values->setPlaceholderText(QStringLiteral(
            "Pset_WallCommon.FireRating=EI60\nPset_WallCommon.IsExternal=true"));
        form->addRow(tr("Schedule:"), scheduleName);
        form->addRow(tr("Key:"), keyName);
        form->addRow(tr("Values:"), values);
        auto* ok = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &editor);
        form->addRow(ok);
        connect(ok, &QDialogButtonBox::accepted, &editor, &QDialog::accept);
        connect(ok, &QDialogButtonBox::rejected, &editor, &QDialog::reject);
        if (editor.exec() != QDialog::Accepted)
            return;
        const QString name = scheduleName->text().trimmed();
        const QString key = keyName->text().trimmed();
        if (name.isEmpty() || key.isEmpty())
            return;
        QJsonObject props;
        for (const QString& raw : values->toPlainText().split(QLatin1Char('\n'))) {
            const QString line = raw.trimmed();
            if (line.isEmpty())
                continue;
            const int eq = line.indexOf(QLatin1Char('='));
            const int dot = line.indexOf(QLatin1Char('.'));
            if (eq <= dot || dot <= 0)
                continue;
            const QString pset = line.left(dot).trimmed();
            const QString prop = line.mid(dot + 1, eq - dot - 1).trimmed();
            const QString text = line.mid(eq + 1).trimmed();
            if (pset.isEmpty() || prop.isEmpty())
                continue;
            QJsonValue value(text);
            if (text.compare(QLatin1String("true"), Qt::CaseInsensitive) == 0)
                value = true;
            else if (text.compare(QLatin1String("false"), Qt::CaseInsensitive) == 0)
                value = false;
            else {
                bool number = false;
                const double n = text.toDouble(&number);
                if (number)
                    value = n;
            }
            QJsonObject psetValues = props.value(pset).toObject();
            psetValues.insert(prop, value);
            props.insert(pset, psetValues);
        }
        QString id = schedules->currentItem() ? schedules->currentItem()->data(Qt::UserRole).toString() : QString();
        if (id.isEmpty())
            id = name.toLower().replace(QRegularExpression(QStringLiteral("[^a-z0-9]+")), QStringLiteral("-"));
        QJsonObject existing = table.value(id).toObject();
        QJsonObject keyTable = existing.value("keys").toObject();
        keyTable.insert(key, props);
        const QJsonObject r = bridge("save_key_schedule",
            {id, name, QString::fromUtf8(QJsonDocument(keyTable).toJson(QJsonDocument::Compact)), QStringLiteral("[]")});
        if (!r.value("ok").toBool()) {
            showError(tr("Key schedules"), r.value("error").toString());
            return;
        }
        m_settings = r.value("settings").toObject();
        setWindowModified(isDirty());
        load();
        for (int i = 0; i < schedules->count(); ++i)
            if (schedules->item(i)->data(Qt::UserRole).toString() == id)
                schedules->setCurrentRow(i);
        fillKeys();
    });
    connect(remove, &QPushButton::clicked, &dialog, [&] {
        QListWidgetItem* current = schedules->currentItem();
        QListWidgetItem* item = keys->currentItem();
        if (current == nullptr || item == nullptr)
            return;
        const QString id = current->data(Qt::UserRole).toString();
        QJsonObject schedule = table.value(id).toObject();
        QJsonObject keyTable = schedule.value("keys").toObject();
        keyTable.remove(item->text());
        const QJsonObject r = bridge("save_key_schedule",
            {id, schedule.value("name").toString(),
             QString::fromUtf8(QJsonDocument(keyTable).toJson(QJsonDocument::Compact)), QStringLiteral("[]")});
        if (!r.value("ok").toBool()) {
            showError(tr("Key schedules"), r.value("error").toString());
            return;
        }
        m_settings = r.value("settings").toObject();
        setWindowModified(isDirty());
        load();
        fillKeys();
    });
    connect(apply, &QPushButton::clicked, &dialog, [&] {
        QListWidgetItem* current = schedules->currentItem();
        QListWidgetItem* item = keys->currentItem();
        if (current == nullptr || item == nullptr)
            return;
        if (m_selection.isEmpty()) {
            m_status->showMessage(tr("Select elements first"));
            return;
        }
        const QJsonObject r = bridge("apply_key",
            {current->data(Qt::UserRole).toString(), item->text(), jsonList(m_selection)});
        if (!r.value("ok").toBool()) {
            showError(tr("Key schedules"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Key \"%1\" applied to %n element(s)", nullptr, r.value("count").toInt())
            .arg(item->text()));
    });
    dialog.exec();
}

void MainWindow::areaBoundariesCommand()
{
    // W12.2: mark closed polylines as area boundaries, tag them and see scheme totals.
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Area boundaries"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* list = new QListWidget(&dialog);
    list->setObjectName(QStringLiteral("areaBoundaryList"));
    layout->addWidget(list);
    auto refresh = [this, list] {
        list->clear();
        const QJsonObject data = bridge("area_boundaries", {m_levels->activeStorey()});
        if (!data.value("ok").toBool())
            return;
        for (const QJsonValue& v : data.value("boundaries").toArray()) {
            const QJsonObject b = v.toObject();
            const QString name = b.value("name").toString().isEmpty() ? tr("Area")
                                                                     : b.value("name").toString();
            auto* item = new QListWidgetItem(tr("%1  (%2, %3 m²)")
                .arg(name, b.value("scheme").toString(),
                     QString::number(b.value("area").toDouble(), 'f', 2)), list);
            item->setData(Qt::UserRole, b.value("guid").toString());
        }
    };
    refresh();
    auto* row = new QHBoxLayout;
    auto* mark = new QPushButton(tr("Mark selection..."), &dialog);
    mark->setObjectName(QStringLiteral("areaMark"));
    auto* tag = new QPushButton(tr("Tag all"), &dialog);
    tag->setObjectName(QStringLiteral("areaTag"));
    auto* remove = new QPushButton(tr("Delete"), &dialog);
    remove->setObjectName(QStringLiteral("areaDelete"));
    auto* colours = new QPushButton(tr("Colours..."), &dialog);
    colours->setObjectName(QStringLiteral("areaColours"));
    colours->setToolTip(tr("Fill area boundaries by scheme or name and show a legend"));
    row->addWidget(mark);
    row->addWidget(tag);
    row->addWidget(colours);
    row->addWidget(remove);
    layout->addLayout(row);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    layout->addWidget(buttons);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(colours, &QPushButton::clicked, &dialog, [this] {
        const QJsonObject scheme = bridge("area_color_scheme");
        if (!scheme.value("ok").toBool()) {
            showError(tr("Area colours"), scheme.value("error").toString());
            return;
        }
        QDialog editor(this);
        editor.setWindowTitle(tr("Area colours"));
        auto* form = new QFormLayout(&editor);
        auto* by = new QComboBox(&editor);
        by->setObjectName(QStringLiteral("areaColourBy"));
        by->addItem(tr("Scheme"), QStringLiteral("scheme"));
        by->addItem(tr("Name"), QStringLiteral("name"));
        by->setCurrentIndex(std::max(0, by->findData(scheme.value("by").toString())));
        form->addRow(tr("Colour by:"), by);
        auto* list = new QListWidget(&editor);
        list->setObjectName(QStringLiteral("areaColourList"));
        QHash<QString, QString> colours;
        const QJsonObject entries = scheme.value("entries").toObject();
        const QString fallback = scheme.value("default").toString();
        for (const QJsonValue& v : scheme.value("values").toArray()) {
            const QString value = v.toString();
            const QString colour = entries.value(value).toString(fallback);
            colours.insert(value, colour);
            auto* item = new QListWidgetItem(value, list);
            item->setData(Qt::UserRole, value);
            if (!colour.isEmpty())
                item->setBackground(QColor(colour));
        }
        form->addRow(tr("Values:"), list);
        auto* pick = new QPushButton(tr("Colour..."), &editor);
        pick->setObjectName(QStringLiteral("areaColourPick"));
        form->addRow(pick);
        connect(pick, &QPushButton::clicked, &editor, [&] {
            QListWidgetItem* item = list->currentItem();
            if (item == nullptr)
                return;
            const QString value = item->data(Qt::UserRole).toString();
            QColor current(colours.value(value));
            const QColor chosen = QColorDialog::getColor(current.isValid() ? current : QColor(Qt::white), &editor);
            if (!chosen.isValid())
                return;
            colours[value] = chosen.name();
            item->setBackground(chosen);
        });
        auto* legend = new QCheckBox(tr("Show legend"), &editor);
        legend->setObjectName(QStringLiteral("areaColourLegend"));
        legend->setChecked(scheme.value("legend").toBool());
        form->addRow(legend);
        auto* ok = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &editor);
        form->addRow(ok);
        connect(ok, &QDialogButtonBox::accepted, &editor, &QDialog::accept);
        connect(ok, &QDialogButtonBox::rejected, &editor, &QDialog::reject);
        if (editor.exec() != QDialog::Accepted)
            return;
        QJsonObject entriesOut;
        for (auto it = colours.constBegin(); it != colours.constEnd(); ++it)
            if (!it.value().isEmpty())
                entriesOut.insert(it.key(), it.value());
        const QJsonObject r = bridge("set_area_color_scheme", {QString::fromUtf8(QJsonDocument(
            QJsonObject{{"by", by->currentData().toString()}, {"entries", entriesOut},
                        {"legend", legend->isChecked()},
                        {"legend_title", scheme.value("legend_title").toString()}})
            .toJson(QJsonDocument::Compact))});
        if (!r.value("ok").toBool()) {
            showError(tr("Area colours"), r.value("error").toString());
            return;
        }
        m_settings = r.value("settings").toObject();
        setWindowModified(isDirty());
        refreshDrawings();
        m_status->showMessage(tr("Area colours updated"));
    });
    connect(mark, &QPushButton::clicked, &dialog, [this, refresh] {
        if (m_selection.isEmpty()) {
            m_status->showMessage(tr("Select a closed polyline or fill first"));
            return;
        }
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("Mark area boundary"), tr("Name:"),
            QLineEdit::Normal, tr("Area"), &ok).trimmed();
        if (!ok)
            return;
        const QString scheme = QInputDialog::getItem(this, tr("Mark area boundary"), tr("Scheme:"),
            {tr("Rentable"), tr("Gross")}, 0, false, &ok);
        if (!ok)
            return;
        const QString key = scheme == tr("Gross") ? QStringLiteral("gross") : QStringLiteral("rentable");
        int marked = 0;
        for (const QString& guid : m_selection) {
            const QJsonObject r = bridge("mark_area_boundary", {guid, key, name});
            if (r.value("ok").toBool()) {
                afterEdit(r);
                ++marked;
            }
        }
        refresh();
        m_status->showMessage(tr("Marked: %n boundary(ies)", nullptr, marked));
    });
    connect(tag, &QPushButton::clicked, &dialog, [this] {
        const QJsonObject data = bridge("area_boundaries", {m_levels->activeStorey()});
        int tagged = 0;
        for (const QJsonValue& v : data.value("boundaries").toArray()) {
            const QJsonObject b = v.toObject();
            const QJsonArray points = b.value("points").toArray();
            if (points.size() < 3)
                continue;
            double area = 0.0, cx = 0.0, cy = 0.0;
            for (int i = 0; i < points.size(); ++i) {
                const QJsonArray p = points.at(i).toArray();
                const QJsonArray q = points.at((i + 1) % points.size()).toArray();
                const double cross = p.at(0).toDouble() * q.at(1).toDouble()
                    - q.at(0).toDouble() * p.at(1).toDouble();
                area += cross;
                cx += (p.at(0).toDouble() + q.at(0).toDouble()) * cross;
                cy += (p.at(1).toDouble() + q.at(1).toDouble()) * cross;
            }
            if (std::abs(area) < 1e-9)
                continue;
            cx /= 3.0 * area;
            cy /= 3.0 * area;
            const QJsonObject r = bridge("create_area_tag",
                {m_levels->activeStorey(), QString::number(cx, 'g', 17), QString::number(cy, 'g', 17)});
            if (r.value("ok").toBool()) {
                afterEdit(r);
                ++tagged;
            }
        }
        m_status->showMessage(tr("Tagged: %n boundary(ies)", nullptr, tagged));
    });
    connect(remove, &QPushButton::clicked, &dialog, [this, list, refresh] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("delete_area_boundary", {item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Area boundaries"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    dialog.exec();
}

void MainWindow::areaPlanDialog()
{
    const QJsonObject r = bridge("area_plan", {m_levels->activeStorey()});
    if (!r.value("ok").toBool()) {
        showError(tr("Area plan"), r.value("error").toString());
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Area plan"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* totals = new QFormLayout();
    totals->addRow(tr("Gross area:"), new QLabel(tr("%1 m²").arg(r.value("gross").toDouble(), 0, 'f', 2), &dialog));
    totals->addRow(tr("Rentable area:"), new QLabel(tr("%1 m²").arg(r.value("rentable").toDouble(), 0, 'f', 2), &dialog));
    layout->addLayout(totals);
    const QJsonArray items = r.value("rooms").toArray();
    auto* table = new QTableWidget(items.size(), 3, &dialog);
    table->setHorizontalHeaderLabels({tr("Number"), tr("Name"), tr("Area (m²)")});
    table->verticalHeader()->setVisible(false);
    table->horizontalHeader()->setSectionResizeMode(QHeaderView::Stretch);
    for (int i = 0; i < items.size(); ++i) {
        const QJsonObject room = items.at(i).toObject();
        table->setItem(i, 0, new QTableWidgetItem(room.value("number").toString()));
        table->setItem(i, 1, new QTableWidgetItem(room.value("name").toString()));
        table->setItem(i, 2, new QTableWidgetItem(QString::number(room.value("area").toDouble(), 'f', 2)));
    }
    layout->addWidget(table);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    layout->addWidget(buttons);
    dialog.exec();
}

SchedulesDialog* MainWindow::openSchedules(const QString& scheme)
{
    if (!m_schedules) {
        m_schedules = new SchedulesDialog(this);
        // A row click selects its elements in every view and the tree, like a click in the model.
        connect(m_schedules, &SchedulesDialog::selectRequested, this, [this](const QStringList& guids) {
            m_viewport->selectGuids(guids);
            m_tree->selectGuids(guids);
            setSelection(guids);
        });
        connect(m_schedules, &SchedulesDialog::edited, this, [this](const QJsonObject& r) { afterEdit(r); });
        connect(m_schedules, &SchedulesDialog::keySchedulesRequested, this, &MainWindow::keySchedulesCommand); // W5.8
        connect(this, &MainWindow::loadFinished, m_schedules, [this] { m_schedules->modelChanged(); });
    }
    if (!scheme.isEmpty())
        m_schedules->showScheme(scheme);
    else
        m_schedules->refresh();
    if (!m_quiet) {
        m_schedules->show();
        m_schedules->raise();
        m_schedules->activateWindow();
    }
    return m_schedules;
}

void MainWindow::terrainPadDialog()
{
    const QJsonArray terrains = bridge("list_terrains").value("terrains").toArray();
    if (terrains.isEmpty()) {
        showError(tr("Building pad"), tr("Create a terrain first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Building pad"));
    auto* form = new QFormLayout(&dialog);
    auto* terrain = new QComboBox(&dialog);
    for (const auto& value : terrains) {
        const QJsonObject t = value.toObject();
        terrain->addItem(t.value("name").toString(), t.value("guid").toString());
    }
    auto* elevation = new LengthSpinBox(&dialog);
    elevation->setRange(-1000.0, 10000.0);
    auto* points = new QPlainTextEdit(&dialog);
    points->setPlaceholderText(tr("One point per line: x, y (metres); the polygon closes itself"));
    points->setMinimumSize(380, 180);
    form->addRow(tr("Terrain:"), terrain);
    form->addRow(tr("Pad elevation:"), elevation);
    form->addRow(tr("Outline:"), points);
    auto* buttons = new QDialogButtonBox(&dialog);
    auto* add = buttons->addButton(tr("Add pad"), QDialogButtonBox::AcceptRole);
    auto* clear = buttons->addButton(tr("Clear pads"), QDialogButtonBox::ResetRole);
    auto* close = buttons->addButton(tr("Close"), QDialogButtonBox::RejectRole);
    form->addRow(buttons);
    connect(close, &QPushButton::clicked, &dialog, &QDialog::reject);
    connect(clear, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject r = bridge("clear_building_pads", {terrain->currentData().toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Building pad"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Building pads cleared"));
    });
    connect(add, &QPushButton::clicked, &dialog, [&] {
        QJsonArray outline;
        for (const QString& raw : points->toPlainText().split(QLatin1Char('\n'))) {
            const QString line = raw.trimmed();
            if (line.isEmpty())
                continue;
            const QStringList parts = line.split(QRegularExpression(QStringLiteral("[,;\\s]+")), Qt::SkipEmptyParts);
            if (parts.size() < 2)
                continue;
            bool okX = false, okY = false;
            const double x = parts[0].toDouble(&okX), y = parts[1].toDouble(&okY);
            if (okX && okY)
                outline.append(QJsonArray{x, y});
        }
        if (outline.size() < 3) {
            showError(tr("Building pad"), tr("Enter at least three points as x, y"));
            return;
        }
        const QJsonObject r = bridge("set_building_pad", {terrain->currentData().toString(),
            QString::fromUtf8(QJsonDocument(outline).toJson(QJsonDocument::Compact)),
            QString::number(elevation->value(), 'f', 3)});
        if (!r.value("ok").toBool()) {
            showError(tr("Building pad"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        const QJsonObject volumes = bridge("pad_cut_fill", {terrain->currentData().toString()});
        if (volumes.value("ok").toBool())
            m_status->showMessage(tr("Building pad applied — cut %1 m³, fill %2 m³")
                .arg(volumes.value("cut").toDouble(), 0, 'f', 2)
                .arg(volumes.value("fill").toDouble(), 0, 'f', 2));
        else
            m_status->showMessage(tr("Building pad applied"));
    });
    dialog.exec();
}

void MainWindow::keynotesDialog()
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Keynotes"));
    dialog.resize(680, 420);
    auto* layout = new QVBoxLayout(&dialog);
    auto* table = new QTableWidget(&dialog);
    table->setColumnCount(3);
    table->setHorizontalHeaderLabels({tr("Code"), tr("Text"), tr("Category")});
    table->horizontalHeader()->setStretchLastSection(true);
    table->horizontalHeader()->setSectionResizeMode(1, QHeaderView::Stretch);
    table->setSelectionBehavior(QAbstractItemView::SelectRows);
    table->setSelectionMode(QAbstractItemView::SingleSelection);
    table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    layout->addWidget(table, 1);
    auto* buttons = new QHBoxLayout;
    layout->addLayout(buttons);
    QJsonArray keynotes;
    auto refresh = [&] {
        keynotes = bridge("keynote_table").value("keynotes").toArray();
        table->setRowCount(keynotes.size());
        for (int i = 0; i < keynotes.size(); ++i) {
            const QJsonObject entry = keynotes[i].toObject();
            table->setItem(i, 0, new QTableWidgetItem(entry.value("code").toString()));
            table->setItem(i, 1, new QTableWidgetItem(entry.value("text").toString()));
            table->setItem(i, 2, new QTableWidgetItem(entry.value("category").toString()));
        }
        if (table->rowCount())
            table->selectRow(0);
    };
    refresh();
    auto current = [&]() -> QJsonObject {
        const int row = table->currentRow();
        return row >= 0 && row < keynotes.size() ? keynotes[row].toObject() : QJsonObject();
    };
    auto editEntry = [&](const QJsonObject& entry) {
        QDialog sub(&dialog);
        sub.setWindowTitle(entry.isEmpty() ? tr("New keynote") : tr("Edit keynote"));
        auto* form = new QFormLayout(&sub);
        auto* code = new QLineEdit(entry.value("code").toString(), &sub);
        auto* text = new QLineEdit(entry.value("text").toString(), &sub);
        auto* category = new QLineEdit(entry.value("category").toString(), &sub);
        form->addRow(tr("Code:"), code);
        form->addRow(tr("Text:"), text);
        form->addRow(tr("Category:"), category);
        auto* ok = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &sub);
        form->addRow(ok);
        connect(ok, &QDialogButtonBox::accepted, &sub, &QDialog::accept);
        connect(ok, &QDialogButtonBox::rejected, &sub, &QDialog::reject);
        if (sub.exec() != QDialog::Accepted)
            return;
        const QJsonObject r = bridge("save_keynote",
            {code->text().trimmed(), text->text().trimmed(), category->text().trimmed()});
        if (!r.value("ok").toBool()) {
            showError(tr("Keynotes"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    };
    auto* add = new QPushButton(tr("New..."), &dialog);
    auto* edit = new QPushButton(tr("Edit..."), &dialog);
    auto* remove = new QPushButton(tr("Delete"), &dialog);
    auto* refreshButton = new QPushButton(tr("Refresh"), &dialog);
    auto* close = new QPushButton(tr("Close"), &dialog);
    for (QPushButton* b : {add, edit, remove, refreshButton})
        buttons->addWidget(b);
    buttons->addStretch(1);
    buttons->addWidget(close);
    connect(add, &QPushButton::clicked, &dialog, [&] { editEntry(QJsonObject()); });
    connect(edit, &QPushButton::clicked, &dialog, [&] {
        if (!current().isEmpty())
            editEntry(current());
    });
    connect(table, &QTableWidget::itemDoubleClicked, &dialog, [&](QTableWidgetItem*) {
        if (!current().isEmpty())
            editEntry(current());
    });
    connect(remove, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject entry = current();
        if (entry.isEmpty())
            return;
        const QJsonObject r = bridge("delete_keynote", {entry.value("code").toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Keynotes"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    connect(refreshButton, &QPushButton::clicked, &dialog, [&] { refresh(); });
    connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
    dialog.exec();
}

void MainWindow::exportImageDialog()
{
    if (!m_viewport) {
        m_status->showMessage(tr("Open a view first"));
        return;
    }
    const QString path = QFileDialog::getSaveFileName(this, tr("Export image"), QString(),
        tr("PNG image (*.png);;JPEG image (*.jpg *.jpeg)"));
    if (path.isEmpty())
        return;
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Image size"));
    auto* form = new QFormLayout(&dialog);
    auto* width = new QSpinBox(&dialog);
    width->setRange(128, 16384);
    width->setValue(1920);
    auto* height = new QSpinBox(&dialog);
    height->setRange(128, 16384);
    height->setValue(1080);
    form->addRow(tr("Width (px):"), width);
    form->addRow(tr("Height (px):"), height);
    auto* photo = new QCheckBox(tr("Photorealistic (ray tracing; slower)"), &dialog);
    photo->setToolTip(tr("Ray-traced shadows and reflections using the model's materials and the sun"));
    auto* global = new QCheckBox(tr("Global illumination (path tracing; very slow)"), &dialog);
    global->setToolTip(tr("Bounces light between surfaces for soft indirect light; much slower"));
    connect(global, &QCheckBox::toggled, photo, [photo](bool on) {
        if (on)
            photo->setChecked(true);
    });
    form->addRow(QString(), photo);
    form->addRow(QString(), global);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QImage image = photo->isChecked()
        ? m_viewport->renderPhoto(width->value(), height->value(), 3, global->isChecked())
        : m_viewport->renderImage(width->value(), height->value());
    if (image.isNull() || !image.save(path)) {
        showError(tr("Export image"), tr("The image could not be rendered or saved."));
        return;
    }
    m_status->showMessage(tr("Image exported: %1").arg(QDir::toNativeSeparators(path)));
}

void MainWindow::importMeshDialog(QString path)
{
    if (path.isEmpty())
        path = QFileDialog::getOpenFileName(this, tr("Import mesh"), QString(),
            tr("Meshes (*.obj *.stl *.ply *.dae *.gltf *.glb *.fbx);;All files (*)"));
    if (path.isEmpty())
        return;
    const QJsonArray storeys = bridge("storeys").value("storeys").toArray();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Import mesh"));
    auto* form = new QFormLayout(&dialog);
    auto* level = new QComboBox(&dialog);
    for (const auto& value : storeys) {
        const QJsonObject storey = value.toObject();
        level->addItem(storey.value("name").toString(), storey.value("guid").toString());
    }
    auto* name = new QLineEdit(QFileInfo(path).completeBaseName(), &dialog);
    auto* scale = new QDoubleSpinBox(&dialog);
    scale->setRange(0.0001, 10000.0);
    scale->setDecimals(4);
    scale->setValue(1.0);
    auto* rotation = new QDoubleSpinBox(&dialog);
    rotation->setRange(-360.0, 360.0);
    rotation->setDecimals(2);
    rotation->setSuffix(tr(" degrees"));
    auto spin = [&](double lo, double hi, double value) {
        auto* box = new LengthSpinBox(&dialog);
        box->setRange(lo, hi);
        box->setValue(value);
        return box;
    };
    auto* x = spin(-1e6, 1e6, 0.0);
    auto* y = spin(-1e6, 1e6, 0.0);
    auto* z = spin(-1e6, 1e6, 0.0);
    form->addRow(tr("Level:"), level);
    form->addRow(tr("Name:"), name);
    form->addRow(tr("Scale:"), scale);
    form->addRow(tr("Rotation:"), rotation);
    form->addRow(tr("X:"), x);
    form->addRow(tr("Y:"), y);
    form->addRow(tr("Z:"), z);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject options{{"name", name->text().trimmed()}, {"scale", scale->value()},
        {"rotation", rotation->value()}, {"x", x->value()}, {"y", y->value()}, {"z", z->value()}};
    const QJsonObject r = bridge("import_mesh", {path, level->currentData().toString(),
        QString::fromUtf8(QJsonDocument(options).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Import mesh"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    if (r.value("guid").isString()) {
        m_viewport->selectGuids({r.value("guid").toString()});
        setSelection({r.value("guid").toString()});
    }
    m_status->showMessage(tr("Mesh imported: %n triangle(s)", nullptr, r.value("triangles").toInt()));
}

void MainWindow::importPointCloudDialog(QString path)
{
    if (path.isEmpty())
        path = QFileDialog::getOpenFileName(this, tr("Import point cloud"), QString(),
            tr("Point clouds (*.xyz *.pts *.csv *.txt *.las *.laz *.e57);;All files (*)"));
    if (path.isEmpty())
        return;
    const QJsonArray storeys = bridge("storeys").value("storeys").toArray();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Import point cloud"));
    auto* form = new QFormLayout(&dialog);
    auto* level = new QComboBox(&dialog);
    for (const auto& value : storeys) {
        const QJsonObject storey = value.toObject();
        level->addItem(storey.value("name").toString(), storey.value("guid").toString());
    }
    auto* name = new QLineEdit(QFileInfo(path).completeBaseName(), &dialog);
    auto* scale = new QDoubleSpinBox(&dialog);
    scale->setRange(0.0001, 10000.0);
    scale->setDecimals(4);
    scale->setValue(1.0);
    auto* rotation = new QDoubleSpinBox(&dialog);
    rotation->setRange(-360.0, 360.0);
    rotation->setDecimals(2);
    rotation->setSuffix(tr(" degrees"));
    auto* maxPoints = new QSpinBox(&dialog);
    maxPoints->setRange(100, 2000000);
    maxPoints->setValue(20000);
    auto* marker = new LengthSpinBox(&dialog);
    marker->setRange(0.001, 2.0);
    marker->setValue(0.03);
    auto spin = [&](double lo, double hi, double value) {
        auto* box = new LengthSpinBox(&dialog);
        box->setRange(lo, hi);
        box->setValue(value);
        return box;
    };
    auto* x = spin(-1e6, 1e6, 0.0);
    auto* y = spin(-1e6, 1e6, 0.0);
    auto* z = spin(-1e6, 1e6, 0.0);
    form->addRow(tr("Level:"), level);
    form->addRow(tr("Name:"), name);
    form->addRow(tr("Scale:"), scale);
    form->addRow(tr("Rotation:"), rotation);
    form->addRow(tr("X:"), x);
    form->addRow(tr("Y:"), y);
    form->addRow(tr("Z:"), z);
    form->addRow(tr("Maximum points:"), maxPoints);
    form->addRow(tr("Marker size:"), marker);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject options{{"name", name->text().trimmed()}, {"scale", scale->value()},
        {"rotation", rotation->value()}, {"x", x->value()}, {"y", y->value()}, {"z", z->value()},
        {"max_points", maxPoints->value()}, {"marker", marker->value()}};
    const QJsonObject r = bridge("import_pointcloud", {path, level->currentData().toString(),
        QString::fromUtf8(QJsonDocument(options).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Import point cloud"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    if (r.value("guid").isString()) {
        m_viewport->selectGuids({r.value("guid").toString()});
        setSelection({r.value("guid").toString()});
    }
    m_status->showMessage(tr("Point cloud imported: %1 of %2 point(s)")
                              .arg(r.value("imported").toInt()).arg(r.value("points").toInt()));
}

void MainWindow::attributesDialog()
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Attribute manager"));
    auto* layout = new QVBoxLayout(&dialog);
    const QJsonObject catalogue = bridge("attribute_catalogue");
    auto* summary = new QLabel(&dialog);
    QStringList counts;
    const QJsonObject groups = catalogue.value("groups").toObject();
    for (auto it = groups.begin(); it != groups.end(); ++it)
        counts << QStringLiteral("%1: %2").arg(it.key()).arg(it.value().toInt());
    summary->setText(counts.join(QStringLiteral(" · ")));
    summary->setWordWrap(true);
    layout->addWidget(summary);
    auto* buttons = new QHBoxLayout;
    auto* exportButton = new QPushButton(tr("Export..."), &dialog);
    auto* importButton = new QPushButton(tr("Import..."), &dialog);
    auto* close = new QPushButton(tr("Close"), &dialog);
    buttons->addWidget(exportButton);
    buttons->addWidget(importButton);
    buttons->addStretch(1);
    buttons->addWidget(close);
    layout->addLayout(buttons);
    connect(exportButton, &QPushButton::clicked, &dialog, [&] {
        QString path = QFileDialog::getSaveFileName(&dialog, tr("Export attributes"), QString(),
            tr("NicBim attributes (*.json)"));
        if (path.isEmpty())
            return;
        if (!path.endsWith(QLatin1String(".json"), Qt::CaseInsensitive))
            path += QStringLiteral(".json");
        const QJsonObject r = bridge("export_attributes", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Attribute manager"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("Attributes exported"));
    });
    connect(importButton, &QPushButton::clicked, &dialog, [&] {
        const QString path = QFileDialog::getOpenFileName(&dialog, tr("Import attributes"), QString(),
            tr("NicBim attributes (*.json)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("import_attributes", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Attribute manager"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Attributes imported"));
    });
    connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
    dialog.exec();
}

void MainWindow::linkModelDialog()
{
    const QString path = QFileDialog::getOpenFileName(this, tr("Link model"), QString(),
        tr("IFC files (*.ifc);;All files (*)"));
    if (path.isEmpty())
        return;
    const QJsonObject r = bridge("link_model", {path});
    if (!r.value("ok").toBool()) {
        showError(tr("Link model"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    rebuildLinkWatch();
    m_status->showMessage(tr("Linked model: %n element(s)", nullptr, r.value("elements").toInt()));
}

void MainWindow::linksDialog()
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Linked models"));
    dialog.resize(760, 360);
    auto* layout = new QVBoxLayout(&dialog);
    auto* table = new QTableWidget(&dialog);
    table->setColumnCount(5);
    table->setHorizontalHeaderLabels({tr("Name"), tr("Path"), tr("Elements"), tr("Updated"), tr("Status")});
    table->horizontalHeader()->setStretchLastSection(true);
    table->horizontalHeader()->setSectionResizeMode(1, QHeaderView::Stretch);
    table->setSelectionBehavior(QAbstractItemView::SelectRows);
    table->setSelectionMode(QAbstractItemView::SingleSelection);
    table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    layout->addWidget(table, 1);
    auto* buttons = new QHBoxLayout;
    layout->addLayout(buttons);
    QJsonArray links;
    auto refresh = [&] {
        links = bridge("list_links").value("links").toArray();
        QJsonObject stale;
        for (const auto& value : bridge("stale_links").value("links").toArray()) {
            const QJsonObject entry = value.toObject();
            if (entry.value("changed").toBool())
                stale.insert(entry.value("guid").toString(), entry.value("reason").toString());
        }
        table->setRowCount(links.size());
        for (int i = 0; i < links.size(); ++i) {
            const QJsonObject link = links[i].toObject();
            const QString guid = link.value("guid").toString();
            auto* name = new QTableWidgetItem(link.value("name").toString());
            name->setData(Qt::UserRole, guid);
            table->setItem(i, 0, name);
            auto* path = new QTableWidgetItem(link.value("path").toString());
            path->setToolTip(link.value("path").toString());
            table->setItem(i, 1, path);
            table->setItem(i, 2, new QTableWidgetItem(QString::number(link.value("elements").toInt())));
            table->setItem(i, 3, new QTableWidgetItem(link.value("updated").toString()));
            QString status;
            if (stale.contains(guid)) {
                const QString reason = stale.value(guid).toString();
                status = reason == QLatin1String("missing") ? tr("Missing")
                        : reason == QLatin1String("unreadable") ? tr("Unreadable") : tr("Changed");
            }
            table->setItem(i, 4, new QTableWidgetItem(status));
        }
        if (table->rowCount())
            table->selectRow(0);
    };
    refresh();
    rebuildLinkWatch();
    auto current = [&]() -> QJsonObject {
        const int row = table->currentRow();
        return row >= 0 && row < links.size() ? links[row].toObject() : QJsonObject();
    };
    auto* openSource = new QPushButton(tr("Open source"), &dialog); // D140: edit the linked file live
    openSource->setToolTip(tr("Open the linked IFC in a second NicBim window; saving it updates this link"));
    auto* makeEditable = new QPushButton(tr("Make editable..."), &dialog); // D141
    makeEditable->setToolTip(tr("Replace this read-only link with normal, editable elements tagged with their source identity"));
    auto* monitor = new QPushButton(tr("Monitor changes..."), &dialog);
    auto* syncMonitored = new QPushButton(tr("Sync monitored..."), &dialog); // D142
    syncMonitored->setToolTip(tr("Apply changed source attributes and properties to host copies that were not edited here"));
    auto* pushMonitored = new QPushButton(tr("Push edits to source..."), &dialog); // D151
    pushMonitored->setToolTip(tr("Write local edits of monitored copies back to their linked IFC files"));
    auto* updateChanged = new QPushButton(tr("Update changed"), &dialog);
    auto* update = new QPushButton(tr("Update"), &dialog);
    auto* remove = new QPushButton(tr("Unlink"), &dialog);
    auto* close = new QPushButton(tr("Close"), &dialog);
    buttons->addWidget(openSource);
    buttons->addWidget(makeEditable);
    buttons->addWidget(monitor);
    buttons->addWidget(syncMonitored);
    buttons->addWidget(pushMonitored);
    buttons->addWidget(updateChanged);
    buttons->addWidget(update);
    buttons->addWidget(remove);
    buttons->addStretch(1);
    buttons->addWidget(close);
    connect(makeEditable, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject link = current();
        if (link.isEmpty())
            return;
        if (QMessageBox::question(&dialog, tr("Make editable"),
                tr("Replace the link to \"%1\" with editable copies?").arg(link.value("name").toString()))
            != QMessageBox::Yes)
            return;
        const QJsonObject r = bridge("explode_link", {link.value("guid").toString(), QString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Linked models"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
        m_status->showMessage(tr("%n editable element(s) copied", nullptr, r.value("count").toInt()));
    });
    connect(monitor, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject r = bridge("monitor_status");
        if (!r.value("ok").toBool()) {
            showError(tr("Linked models"), r.value("error").toString());
            return;
        }
        QStringList lines;
        for (const auto& value : r.value("sources").toArray()) {
            const QJsonObject source = value.toObject();
            lines << tr("%1: %2 changed, %3 removed, %4 new")
                         .arg(source.value("path").toString())
                         .arg(source.value("changed_elements").toArray().size())
                         .arg(source.value("removed").toArray().size())
                         .arg(source.value("added").toArray().size());
        }
        QMessageBox::information(&dialog, tr("Monitor changes"),
                                 lines.isEmpty() ? tr("No monitored linked models.") : lines.join(QLatin1Char('\n')));
    });
    connect(syncMonitored, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject r = bridge("sync_monitored", {QStringLiteral("safe"), QStringLiteral("false")});
        if (!r.value("ok").toBool()) {
            showError(tr("Linked models"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
        m_status->showMessage(tr("Monitored links: %1 applied, %2 conflict(s)")
                                  .arg(r.value("applied").toArray().size())
                                  .arg(r.value("conflicts").toArray().size()));
    });
    connect(pushMonitored, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject r = bridge("push_monitored", {QStringLiteral("safe"), QStringLiteral("false")});
        if (!r.value("ok").toBool()) {
            showError(tr("Linked models"), r.value("error").toString());
            return;
        }
        if (!r.value("applied").toArray().isEmpty())
            afterEdit(r);
        refresh();
        m_status->showMessage(tr("Monitored links: %1 pushed, %2 conflict(s)")
                                  .arg(r.value("applied").toArray().size())
                                  .arg(r.value("conflicts").toArray().size()));
    });
    connect(openSource, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject link = current();
        const QString path = link.value("path").toString();
        if (path.isEmpty() || !QFileInfo::exists(path)) {
            showError(tr("Linked models"), tr("The linked file is missing."));
            return;
        }
        if (!QProcess::startDetached(QCoreApplication::applicationFilePath(), {path}))
            showError(tr("Linked models"), tr("Could not start another NicBim window."));
    });
    connect(updateChanged, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject r = bridge("refresh_links", {QString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Linked models"), r.value("error").toString());
            return;
        }
        if (!r.value("refreshed").toArray().isEmpty())
            afterEdit(r);
        refresh();
    });
    connect(update, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject link = current();
        if (link.isEmpty())
            return;
        const QJsonObject r = bridge("update_link", {link.value("guid").toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Linked models"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    connect(remove, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject link = current();
        if (link.isEmpty())
            return;
        if (QMessageBox::question(&dialog, tr("Unlink"),
                tr("Remove the link to \"%1\"?").arg(link.value("name").toString())) != QMessageBox::Yes)
            return;
        const QJsonObject r = bridge("unlink", {link.value("guid").toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Linked models"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
    dialog.exec();
}

void MainWindow::meshLinksDialog() // D221: live Rhino/Grasshopper mesh exports
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Rhino/Grasshopper links"));
    dialog.resize(760, 360);
    auto* layout = new QVBoxLayout(&dialog);
    auto* table = new QTableWidget(&dialog);
    table->setColumnCount(4);
    table->setHorizontalHeaderLabels({tr("Name"), tr("File"), tr("Triangles"), tr("Updated")});
    table->horizontalHeader()->setStretchLastSection(true);
    table->horizontalHeader()->setSectionResizeMode(1, QHeaderView::Stretch);
    table->setSelectionBehavior(QAbstractItemView::SelectRows);
    table->setSelectionMode(QAbstractItemView::SingleSelection);
    table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    layout->addWidget(table, 1);
    auto* buttons = new QHBoxLayout;
    layout->addLayout(buttons);
    QJsonArray links;
    auto refresh = [&] {
        links = bridge("mesh_links").value("links").toArray();
        table->setRowCount(links.size());
        for (int i = 0; i < links.size(); ++i) {
            const QJsonObject link = links[i].toObject();
            auto* name = new QTableWidgetItem(link.value("name").toString());
            name->setData(Qt::UserRole, link.value("guid").toString());
            if (link.value("stale").toBool())
                name->setToolTip(tr("The file changed or is missing: press Update"));
            table->setItem(i, 0, name);
            auto* path = new QTableWidgetItem(link.value("path").toString());
            path->setToolTip(link.value("path").toString());
            table->setItem(i, 1, path);
            table->setItem(i, 2, new QTableWidgetItem(QString::number(link.value("triangles").toInt())));
            table->setItem(i, 3, new QTableWidgetItem(link.value("updated").toString()));
        }
        if (table->rowCount())
            table->selectRow(0);
    };
    refresh();
    rebuildLinkWatch();
    auto current = [&]() -> QJsonObject {
        const int row = table->currentRow();
        return row >= 0 && row < links.size() ? links[row].toObject() : QJsonObject();
    };
    auto* add = new QPushButton(tr("Add..."), &dialog);
    add->setToolTip(tr("Link a mesh file exported from Rhino or Grasshopper"));
    auto* update = new QPushButton(tr("Update"), &dialog);
    auto* remove = new QPushButton(tr("Remove"), &dialog);
    auto* close = new QPushButton(tr("Close"), &dialog);
    buttons->addWidget(add);
    buttons->addWidget(update);
    buttons->addWidget(remove);
    buttons->addStretch(1);
    buttons->addWidget(close);
    connect(add, &QPushButton::clicked, &dialog, [&] {
        const QString path = QFileDialog::getOpenFileName(&dialog, tr("Link a Rhino/Grasshopper export"),
            QString(), tr("Mesh files (*.obj *.stl *.ply *.dae *.gltf *.glb *.fbx);;All files (*)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("add_mesh_link",
            {path, m_levels->activeStorey(), QJsonDocument(QJsonObject{{"name", QFileInfo(path).completeBaseName()}})
                                                        .toJson(QJsonDocument::Compact)});
        if (!r.value("ok").toBool()) {
            showError(tr("Rhino/Grasshopper link"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
        rebuildLinkWatch();
        m_status->showMessage(tr("Linked %1").arg(QFileInfo(path).fileName()));
    });
    connect(update, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject link = current();
        if (link.isEmpty())
            return;
        const QJsonObject r = bridge("refresh_mesh_links", {link.value("guid").toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Rhino/Grasshopper link"), r.value("error").toString());
            return;
        }
        if (!r.value("updated").toArray().isEmpty())
            afterEdit(r);
        if (!r.value("errors").toArray().isEmpty())
            showError(tr("Rhino/Grasshopper link"),
                r.value("errors").toArray().first().toObject().value("error").toString());
        refresh();
    });
    connect(remove, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject link = current();
        if (link.isEmpty())
            return;
        const QJsonObject r = bridge("remove_mesh_link", {link.value("guid").toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Rhino/Grasshopper link"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
        rebuildLinkWatch();
    });
    connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
    dialog.exec();
}

void MainWindow::visualScriptsDialog() // D223: linear visual scripts
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Visual scripts"));
    dialog.resize(700, 420);
    auto* layout = new QVBoxLayout(&dialog);
    auto* table = new QTableWidget(&dialog);
    table->setColumnCount(2);
    table->setHorizontalHeaderLabels({tr("Name"), tr("Steps")});
    table->horizontalHeader()->setStretchLastSection(true);
    table->setSelectionBehavior(QAbstractItemView::SelectRows);
    table->setSelectionMode(QAbstractItemView::SingleSelection);
    table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    layout->addWidget(table, 1);
    auto* buttons = new QHBoxLayout;
    layout->addLayout(buttons);
    QJsonArray scripts;
    auto refresh = [&] {
        scripts = bridge("pipelines").value("pipelines").toArray();
        table->setRowCount(scripts.size());
        for (int i = 0; i < scripts.size(); ++i) {
            const QJsonObject script = scripts[i].toObject();
            auto* name = new QTableWidgetItem(script.value("name").toString());
            name->setData(Qt::UserRole, script.value("name").toString());
            table->setItem(i, 0, name);
            table->setItem(i, 1, new QTableWidgetItem(QString::number(script.value("steps").toArray().size())));
        }
        if (table->rowCount())
            table->selectRow(0);
    };
    refresh();
    auto current = [&]() -> QJsonObject {
        const int row = table->currentRow();
        return row >= 0 && row < scripts.size() ? scripts[row].toObject() : QJsonObject();
    };
    auto editScript = [&](const QString& startName, const QJsonArray& startSteps) {
        QDialog editor(&dialog);
        editor.setWindowTitle(tr("Visual script"));
        editor.resize(560, 380);
        auto* editorLayout = new QVBoxLayout(&editor);
        auto* name = new QLineEdit(startName, &editor);
        name->setObjectName(QStringLiteral("visualScriptName"));
        editorLayout->addWidget(name);
        auto* steps = new QPlainTextEdit(&editor);
        steps->setObjectName(QStringLiteral("visualScriptSteps"));
        steps->setPlainText(QString::fromUtf8(QJsonDocument(startSteps).toJson(QJsonDocument::Indented)));
        editorLayout->addWidget(steps, 1);
        auto* hint = new QLabel(tr("A JSON list of steps: {\"op\": \"massing\", \"args\": {...}}. "
                                   "Use \"$1\" for the first step's new element."), &editor);
        hint->setWordWrap(true);
        editorLayout->addWidget(hint);
        auto* editorButtons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &editor);
        editorLayout->addWidget(editorButtons);
        connect(editorButtons, &QDialogButtonBox::accepted, &editor, &QDialog::accept);
        connect(editorButtons, &QDialogButtonBox::rejected, &editor, &QDialog::reject);
        if (editor.exec() != QDialog::Accepted)
            return;
        const QJsonObject r = bridge("save_pipeline", {name->text(), steps->toPlainText()});
        if (!r.value("ok").toBool()) {
            showError(tr("Visual scripts"), r.value("error").toString());
            return;
        }
        refresh();
    };
    auto* add = new QPushButton(tr("New..."), &dialog);
    auto* edit = new QPushButton(tr("Edit..."), &dialog);
    auto* run = new QPushButton(tr("Run"), &dialog);
    auto* remove = new QPushButton(tr("Delete"), &dialog);
    auto* close = new QPushButton(tr("Close"), &dialog);
    buttons->addWidget(add);
    buttons->addWidget(edit);
    buttons->addWidget(run);
    buttons->addWidget(remove);
    buttons->addStretch(1);
    buttons->addWidget(close);
    connect(add, &QPushButton::clicked, &dialog, [&] { editScript(QString(), QJsonArray()); });
    connect(edit, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject script = current();
        if (script.isEmpty())
            return;
        editScript(script.value("name").toString(), script.value("steps").toArray());
    });
    connect(run, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject script = current();
        if (script.isEmpty())
            return;
        const QJsonObject r = bridge("run_pipeline", {script.value("name").toString(), m_levels->activeStorey()});
        if (!r.value("ok").toBool()) {
            showError(tr("Visual scripts"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Ran \"%1\": %n step(s)", nullptr, r.value("results").toArray().size())
                                  .arg(script.value("name").toString()));
    });
    connect(remove, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject script = current();
        if (script.isEmpty())
            return;
        if (QMessageBox::question(&dialog, tr("Visual scripts"),
                tr("Delete \"%1\"?").arg(script.value("name").toString())) != QMessageBox::Yes)
            return;
        const QJsonObject r = bridge("delete_pipeline", {script.value("name").toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Visual scripts"), r.value("error").toString());
            return;
        }
        refresh();
    });
    connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
    dialog.exec();
}

void MainWindow::analyticalModelDialog() // D224: derived structural analytical model
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Analytical model"));
    dialog.resize(520, 260);
    auto* layout = new QVBoxLayout(&dialog);
    auto* summary = new QLabel(&dialog);
    summary->setWordWrap(true);
    layout->addWidget(summary);
    auto* note = new QLabel(tr("A geometry-only idealisation: columns and beams become curve members, "
                               "slabs and roofs surface members. Loads, supports and results stay with "
                               "the structural engineer."), &dialog);
    note->setWordWrap(true);
    layout->addWidget(note);
    layout->addStretch(1);
    auto* buttons = new QHBoxLayout;
    layout->addLayout(buttons);
    auto* derive = new QPushButton(tr("Derive / update"), &dialog);
    auto* remove = new QPushButton(tr("Remove"), &dialog);
    auto* close = new QPushButton(tr("Close"), &dialog);
    buttons->addWidget(derive);
    buttons->addWidget(remove);
    buttons->addStretch(1);
    buttons->addWidget(close);
    auto refresh = [&] {
        const QJsonObject current = bridge("analysis_model");
        const QJsonObject model = current.value("model").toObject();
        if (model.isEmpty()) {
            summary->setText(tr("No analytical model yet. Derive one from the physical model."));
            remove->setEnabled(false);
        } else {
            summary->setText(tr("%1: %2 curve member(s), %3 surface member(s), updated %4")
                                 .arg(model.value("name").toString())
                                 .arg(model.value("curves").toInt())
                                 .arg(model.value("surfaces").toInt())
                                 .arg(model.value("updated").toString()));
            remove->setEnabled(true);
        }
    };
    refresh();
    connect(derive, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject r = bridge("create_analysis_model", {tr("Analytical model")});
        if (!r.value("ok").toBool()) {
            showError(tr("Analytical model"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
        m_status->showMessage(tr("Analytical model: %1 curve(s), %2 surface(s)")
                                  .arg(r.value("curves").toInt())
                                  .arg(r.value("surfaces").toInt()));
    });
    connect(remove, &QPushButton::clicked, &dialog, [&] {
        if (QMessageBox::question(&dialog, tr("Analytical model"),
                tr("Remove the derived analytical model? The physical model is not changed.")) != QMessageBox::Yes)
            return;
        const QJsonObject r = bridge("remove_analysis_model");
        if (!r.value("ok").toBool()) {
            showError(tr("Analytical model"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
    dialog.exec();
}

void MainWindow::aiVisualiserDialog() // D225: sketch to image through an external model
{
    const QJsonObject config = bridge("visualiser_config");
    QDialog dialog(this);
    dialog.setWindowTitle(tr("AI visualiser"));
    dialog.resize(600, 380);
    auto* layout = new QVBoxLayout(&dialog);
    auto* form = new QFormLayout;
    layout->addLayout(form);
    auto* sketch = new QLineEdit(&dialog);
    sketch->setObjectName(QStringLiteral("aiSketchPath"));
    auto* browseSketch = new QPushButton(tr("Browse..."), &dialog);
    auto* sketchRow = new QHBoxLayout;
    sketchRow->addWidget(sketch, 1);
    sketchRow->addWidget(browseSketch);
    form->addRow(tr("Sketch:"), sketchRow);
    auto* prompt = new QPlainTextEdit(&dialog);
    prompt->setObjectName(QStringLiteral("aiPrompt"));
    prompt->setPlaceholderText(tr("Describe the mood, materials and light, e.g. "
                                  "\"warm timber interior at dusk, soft light, photorealistic\""));
    form->addRow(tr("Prompt:"), prompt);
    auto* output = new QLineEdit(&dialog);
    output->setObjectName(QStringLiteral("aiOutputPath"));
    output->setPlaceholderText(tr("Next to the sketch as <name>-ai.png"));
    auto* browseOutput = new QPushButton(tr("Save as..."), &dialog);
    auto* outputRow = new QHBoxLayout;
    outputRow->addWidget(output, 1);
    outputRow->addWidget(browseOutput);
    form->addRow(tr("Output:"), outputRow);
    auto* size = new QComboBox(&dialog);
    for (const auto& value : config.value("sizes").toArray())
        size->addItem(value.toString(), value.toString());
    form->addRow(tr("Size:"), size);
    auto* status = new QLabel(&dialog);
    status->setWordWrap(true);
    layout->addWidget(status);
    const QString endpoint = config.value("endpoint").toString();
    const QString model = config.value("model").toString();
    auto* modelInfo = new QLabel(config.value("configured").toBool()
            ? tr("Model: %1 at %2").arg(model, endpoint)
            : tr("No image model configured. Set KIMBIM_IMAGE_API_KEY (and optionally "
                 "KIMBIM_IMAGE_ENDPOINT / KIMBIM_IMAGE_MODEL) before starting the app."),
        &dialog);
    modelInfo->setWordWrap(true);
    layout->addWidget(modelInfo);
    layout->addStretch(1);
    auto* buttons = new QHBoxLayout;
    layout->addLayout(buttons);
    auto* generate = new QPushButton(tr("Generate"), &dialog);
    auto* close = new QPushButton(tr("Close"), &dialog);
    buttons->addStretch(1);
    buttons->addWidget(generate);
    buttons->addWidget(close);
    connect(browseSketch, &QPushButton::clicked, &dialog, [&] {
        const QString path = QFileDialog::getOpenFileName(&dialog, tr("Choose a sketch"),
            QString(), tr("Images (*.png *.jpg *.jpeg *.webp)"));
        if (!path.isEmpty())
            sketch->setText(path);
    });
    connect(browseOutput, &QPushButton::clicked, &dialog, [&] {
        const QString path = QFileDialog::getSaveFileName(&dialog, tr("Save the visualisation"),
            output->text(), tr("PNG image (*.png)"));
        if (!path.isEmpty())
            output->setText(path);
    });
    connect(generate, &QPushButton::clicked, &dialog, [&] {
        status->setText(tr("Generating..."));
        QGuiApplication::setOverrideCursor(Qt::WaitCursor);
        const QJsonObject r = bridge("render_sketch", {sketch->text(), prompt->toPlainText(),
            output->text(), size->currentData().toString()});
        QGuiApplication::restoreOverrideCursor();
        if (!r.value("ok").toBool()) {
            status->setText(r.value("error").toString());
            return;
        }
        status->setText(tr("Saved %1 (%2 KB)").arg(r.value("path").toString())
                            .arg(r.value("bytes").toInt() / 1024));
        QDesktopServices::openUrl(QUrl::fromLocalFile(r.value("path").toString()));
    });
    connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
    dialog.exec();
}

void MainWindow::rebuildLinkWatch()
{
    if (!m_linkWatcher)
        return;
    QStringList paths;
    for (const auto& value : bridge("list_links").value("links").toArray()) {
        const QString path = value.toObject().value("path").toString();
        if (!path.isEmpty() && QFileInfo::exists(path))
            paths << path;
    }
    for (const auto& value : bridge("mesh_links").value("links").toArray()) { // D221
        const QString path = value.toObject().value("path").toString();
        if (!path.isEmpty() && QFileInfo::exists(path))
            paths << path;
    }
    paths.removeDuplicates();
    const QStringList watched = m_linkWatcher->files();
    if (!watched.isEmpty())
        m_linkWatcher->removePaths(watched);
    if (!paths.isEmpty())
        m_linkWatcher->addPaths(paths);
}

void MainWindow::refreshLinksIfStale()
{
    const QJsonObject stale = bridge("stale_links");
    int changed = 0;
    for (const auto& value : stale.value("links").toArray())
        if (value.toObject().value("changed").toBool())
            ++changed;
    int meshChanged = bridge("stale_mesh_links").value("links").toArray().size(); // D221
    if (!changed && !meshChanged)
        return;
    if (changed) {
        const QJsonObject r = bridge("refresh_links", {QString()});
        if (!r.value("ok").toBool()) {
            m_status->showMessage(tr("Could not refresh the linked models: %1").arg(r.value("error").toString()));
            return;
        }
        if (!r.value("refreshed").toArray().isEmpty()) {
            afterEdit(r);
            m_status->showMessage(tr("Refreshed %n linked model(s) after their file changed", nullptr,
                                     r.value("refreshed").toArray().size()));
        }
    }
    if (meshChanged) {
        const QJsonObject r = bridge("refresh_mesh_links", {QString()});
        if (r.value("ok").toBool() && !r.value("updated").toArray().isEmpty()) {
            afterEdit(r);
            m_status->showMessage(tr("Refreshed %n Rhino/Grasshopper link(s) after their file changed",
                                     nullptr, r.value("updated").toArray().size()));
        }
    }
    rebuildLinkWatch();
}

void MainWindow::exportIfcDialog()
{
    const QJsonObject options = bridge("export_options");
    if (!options.value("ok").toBool()) {
        showError(tr("Export IFC"), options.value("error").toString());
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Export IFC"));
    auto* form = new QFormLayout(&dialog);
    auto* path = new QLineEdit(&dialog);
    auto* browse = new QPushButton(tr("Browse..."), &dialog);
    auto* pathRow = new QHBoxLayout;
    pathRow->addWidget(path, 1);
    pathRow->addWidget(browse);
    auto* scope = new QComboBox(&dialog);
    for (const char* s : {"all", "selection", "level", "class"})
        scope->addItem(tr(s), QString::fromLatin1(s));
    auto* levels = new QListWidget(&dialog);
    levels->setSelectionMode(QAbstractItemView::MultiSelection);
    for (const auto& value : options.value("levels").toArray()) {
        const QJsonObject level = value.toObject();
        auto* item = new QListWidgetItem(level.value("name").toString(), levels);
        item->setData(Qt::UserRole, level.value("guid").toString());
    }
    auto* classes = new QListWidget(&dialog);
    classes->setSelectionMode(QAbstractItemView::MultiSelection);
    for (const auto& value : options.value("classes").toArray()) {
        const QJsonObject cls = value.toObject();
        auto* item = new QListWidgetItem(QStringLiteral("%1 (%2)").arg(cls.value("name").toString(),
            QString::number(cls.value("count").toInt())), classes);
        item->setData(Qt::UserRole, cls.value("name").toString());
    }
    auto* annotations = new QCheckBox(tr("Include annotations"), &dialog);
    annotations->setChecked(true);
    auto* spaces = new QCheckBox(tr("Include spaces"), &dialog);
    spaces->setChecked(true);
    auto* openings = new QCheckBox(tr("Include openings"), &dialog);
    openings->setChecked(true);
    auto* renames = new QPlainTextEdit(&dialog);
    renames->setPlaceholderText(tr("Pset.Property=NewName, one per line"));
    renames->setMaximumHeight(70);
    form->addRow(tr("Property renames:"), renames);
    form->addRow(tr("File:"), pathRow);
    form->addRow(tr("Scope:"), scope);
    form->addRow(tr("Levels:"), levels);
    form->addRow(tr("Classes:"), classes);
    form->addRow(annotations);
    form->addRow(spaces);
    form->addRow(openings);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(browse, &QPushButton::clicked, &dialog, [&] {
        const QString chosen = QFileDialog::getSaveFileName(&dialog, tr("Export IFC"), path->text(),
            tr("IFC files (*.ifc)"));
        if (!chosen.isEmpty())
            path->setText(chosen);
    });
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    if (path->text().trimmed().isEmpty()) {
        showError(tr("Export IFC"), tr("Choose a file"));
        return;
    }
    QJsonArray levelGuids, classNames;
    for (QListWidgetItem* item : levels->selectedItems())
        levelGuids.append(item->data(Qt::UserRole).toString());
    for (QListWidgetItem* item : classes->selectedItems())
        classNames.append(item->data(Qt::UserRole).toString());
    QJsonArray guids;
    for (const QString& guid : m_selection)
        guids.append(guid);
    QJsonObject propertyMap;
    for (const QString& raw : renames->toPlainText().split(QLatin1Char('\n'))) {
        const QString line = raw.trimmed();
        const int eq = line.indexOf(QLatin1Char('='));
        const int dot = line.indexOf(QLatin1Char('.'));
        if (eq <= dot || dot < 0)
            continue;
        const QString pset = line.left(dot).trimmed();
        const QString prop = line.mid(dot + 1, eq - dot - 1).trimmed();
        const QString target = line.mid(eq + 1).trimmed();
        if (pset.isEmpty() || prop.isEmpty() || target.isEmpty())
            continue;
        QJsonObject psetMap = propertyMap.value(pset).toObject();
        psetMap.insert(prop, target);
        propertyMap.insert(pset, psetMap);
    }
    QJsonObject values{{"scope", scope->currentData().toString()}, {"guids", guids},
        {"levels", levelGuids}, {"classes", classNames},
        {"include_annotations", annotations->isChecked()}, {"include_spaces", spaces->isChecked()},
        {"include_openings", openings->isChecked()}, {"property_map", propertyMap}};
    const QJsonObject r = bridge("ifc_export", {path->text().trimmed(),
        QString::fromUtf8(QJsonDocument(values).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Export IFC"), r.value("error").toString());
        return;
    }
    m_status->showMessage(tr("IFC exported: %n product(s)", nullptr, r.value("products").toInt()));
}

void MainWindow::curtainWallDialog()
{
    if (m_selection.size() != 1) {
        m_status->showMessage(tr("Select one curtain wall first"));
        return;
    }
    const QJsonObject current = bridge("curtain_wall_info", {m_selection.first()});
    if (!current.value("ok").toBool()) {
        showError(tr("Curtain wall"), current.value("error").toString());
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Curtain wall settings"));
    auto* form = new QFormLayout(&dialog);
    auto spin = [&](double lo, double hi, double value, int decimals, const QString& suffix) {
        auto* box = new QDoubleSpinBox(&dialog);
        box->setRange(lo, hi);
        box->setDecimals(decimals);
        box->setValue(value);
        box->setSuffix(suffix);
        return box;
    };
    auto* height = spin(0.1, 100.0, current.value("height").toDouble(3.0), 3, tr(" m"));
    auto* spacing = spin(0.1, 20.0, current.value("spacing").toDouble(1.5), 3, tr(" m"));
    auto* thickness = spin(0.005, 0.5, current.value("panel_thickness").toDouble(0.04), 3, tr(" m"));
    auto* mullionWidth = spin(0.01, 0.5, current.value("mullion_width").toDouble(0.05), 3, tr(" m"));
    auto* mullionDepth = spin(0.01, 0.5, current.value("mullion_depth").toDouble(0.05), 3, tr(" m"));
    auto* railDepth = spin(0.01, 0.5, current.value("rail_depth").toDouble(0.05), 3, tr(" m"));
    form->addRow(tr("Height:"), height);
    form->addRow(tr("Mullion spacing:"), spacing);
    form->addRow(tr("Panel thickness:"), thickness);
    form->addRow(tr("Mullion width:"), mullionWidth);
    form->addRow(tr("Mullion depth:"), mullionDepth);
    form->addRow(tr("Rail depth:"), railDepth);
    QStringList spacingText;
    for (const QJsonValue& v : current.value("spacings").toArray())
        spacingText << QString::number(v.toDouble(), 'g', 6);
    auto* customSpacings = new QLineEdit(spacingText.join(QStringLiteral(", ")), &dialog);
    customSpacings->setPlaceholderText(tr("Blank: uniform mullion spacing"));
    form->addRow(tr("Custom bay spacings:"), customSpacings);
    auto* mullionProfile = new QComboBox(&dialog);
    mullionProfile->addItem(tr("Rectangle"), QStringLiteral("rectangle"));
    mullionProfile->addItem(tr("Circle"), QStringLiteral("circle"));
    mullionProfile->setCurrentIndex(qMax(0, mullionProfile->findData(
        current.value("mullion_profile").toString())));
    form->addRow(tr("Mullion profile:"), mullionProfile);
    // D169: the panels' building material.
    auto* panelMaterial = new QComboBox(&dialog);
    panelMaterial->addItem(tr("None"), QString());
    for (const auto& name : current.value("material_choices").toArray())
        panelMaterial->addItem(name.toString(), name.toString());
    panelMaterial->setCurrentIndex(qMax(0, panelMaterial->findData(current.value("panel_material").toString())));
    form->addRow(tr("Panel material:"), panelMaterial);
    // D126: individual panels: each bay is glass, an opaque solid panel or open.
    const QJsonArray panelList = current.value("panels").toArray();
    auto* panelsTable = new QTableWidget(panelList.size(), 3, &dialog);
    panelsTable->setHorizontalHeaderLabels({tr("Bay"), tr("Kind"), tr("Thickness")});
    panelsTable->horizontalHeader()->setSectionResizeMode(QHeaderView::Stretch);
    panelsTable->verticalHeader()->setVisible(false);
    panelsTable->setMinimumHeight(120);
    for (int i = 0; i < panelList.size(); ++i) {
        const QJsonObject panel = panelList.at(i).toObject();
        auto* bay = new QTableWidgetItem(QString::number(panel.value("index").toInt() + 1));
        bay->setFlags(bay->flags() & ~Qt::ItemIsEditable);
        panelsTable->setItem(i, 0, bay);
        auto* kind = new QComboBox(panelsTable);
        kind->addItem(tr("Glass"), QStringLiteral("glass"));
        kind->addItem(tr("Glass that opens"), QStringLiteral("vent")); // D406
        kind->addItem(tr("Solid panel"), QStringLiteral("solid"));
        kind->addItem(tr("Open"), QStringLiteral("open"));
        kind->setCurrentIndex(qMax(0, kind->findData(panel.value("kind").toString())));
        panelsTable->setCellWidget(i, 1, kind);
        auto* panelThickness = spin(0.005, 0.5, panel.value("thickness").toDouble(0.04), 3, tr(" m"));
        panelThickness->setEnabled(panel.value("kind").toString() == QLatin1String("solid"));
        connect(kind, &QComboBox::currentIndexChanged, panelThickness, [kind, panelThickness] {
            panelThickness->setEnabled(kind->currentData().toString() == QLatin1String("solid"));
        });
        panelsTable->setCellWidget(i, 2, panelThickness);
    }
    form->addRow(tr("Panels:"), panelsTable);
    // D170: copy one bay's settings to every bay, or move it down one bay.
    auto* panelActions = new QHBoxLayout();
    auto* copyPanel = new QPushButton(tr("Copy to all bays"), &dialog);
    auto* movePanel = new QPushButton(tr("Move bay down"), &dialog);
    panelActions->addWidget(copyPanel);
    panelActions->addWidget(movePanel);
    form->addRow(QString(), panelActions);
    connect(copyPanel, &QPushButton::clicked, &dialog, [panelsTable] {
        const int row = panelsTable->currentRow();
        if (row < 0)
            return;
        auto* kind = qobject_cast<QComboBox*>(panelsTable->cellWidget(row, 1));
        auto* thick = qobject_cast<QDoubleSpinBox*>(panelsTable->cellWidget(row, 2));
        if (!kind || !thick)
            return;
        for (int i = 0; i < panelsTable->rowCount(); ++i) {
            auto* k = qobject_cast<QComboBox*>(panelsTable->cellWidget(i, 1));
            auto* t = qobject_cast<QDoubleSpinBox*>(panelsTable->cellWidget(i, 2));
            if (!k || !t)
                continue;
            k->setCurrentIndex(k->findData(kind->currentData().toString()));
            t->setValue(thick->value());
        }
    });
    connect(movePanel, &QPushButton::clicked, &dialog, [panelsTable] {
        const int row = panelsTable->currentRow();
        if (row < 0 || row + 1 >= panelsTable->rowCount())
            return;
        auto* kindA = qobject_cast<QComboBox*>(panelsTable->cellWidget(row, 1));
        auto* kindB = qobject_cast<QComboBox*>(panelsTable->cellWidget(row + 1, 1));
        auto* thickA = qobject_cast<QDoubleSpinBox*>(panelsTable->cellWidget(row, 2));
        auto* thickB = qobject_cast<QDoubleSpinBox*>(panelsTable->cellWidget(row + 1, 2));
        if (!kindA || !kindB || !thickA || !thickB)
            return;
        const QString first = kindA->currentData().toString();
        const double firstThickness = thickA->value();
        kindA->setCurrentIndex(kindA->findData(kindB->currentData().toString()));
        thickA->setValue(thickB->value());
        kindB->setCurrentIndex(kindB->findData(first));
        thickB->setValue(firstThickness);
        panelsTable->setCurrentCell(row + 1, 0);
    });
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject panels;
    for (int i = 0; i < panelsTable->rowCount(); ++i) {
        auto* kind = qobject_cast<QComboBox*>(panelsTable->cellWidget(i, 1));
        auto* panelThickness = qobject_cast<QDoubleSpinBox*>(panelsTable->cellWidget(i, 2));
        if (!kind || !panelThickness)
            continue;
        QJsonObject entry{{"kind", kind->currentData().toString()}};
        if (kind->currentData().toString() == QLatin1String("solid"))
            entry.insert(QStringLiteral("thickness"), panelThickness->value());
        panels.insert(QString::number(i), entry);
    }
    QJsonArray spacingValues;
    for (const QString& part : customSpacings->text().split(QLatin1Char(','))) {
        const QString text = part.trimmed();
        if (text.isEmpty())
            continue;
        bool ok = false;
        const double value = text.toDouble(&ok);
        if (!ok || value <= 0.0) {
            showError(tr("Curtain wall"), tr("Custom spacings are comma-separated widths in metres"));
            return;
        }
        spacingValues.append(value);
    }
    QJsonObject values{{"height", height->value()}, {"spacing", spacing->value()},
        {"panel_thickness", thickness->value()}, {"mullion_width", mullionWidth->value()},
        {"mullion_depth", mullionDepth->value()}, {"rail_depth", railDepth->value()},
        {"spacings", spacingValues}, {"mullion_profile", mullionProfile->currentData().toString()},
        {"panel_material", panelMaterial->currentData().toString()}, {"panels", panels}};
    const QJsonObject r = bridge("update_curtain_wall", {m_selection.first(),
        QString::fromUtf8(QJsonDocument(values).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Curtain wall"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Curtain wall updated"));
}

void MainWindow::issuesDialog()
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Issues"));
    dialog.resize(820, 460);
    auto* layout = new QVBoxLayout(&dialog);
    auto* table = new QTableWidget(&dialog);
    table->setObjectName(QStringLiteral("issuesTable"));
    table->setColumnCount(4);
    table->setHorizontalHeaderLabels({tr("Title"), tr("Status"), tr("Priority"), tr("Assigned to")});
    table->horizontalHeader()->setStretchLastSection(true);
    table->horizontalHeader()->setSectionResizeMode(0, QHeaderView::Stretch);
    table->setSelectionBehavior(QAbstractItemView::SelectRows);
    table->setSelectionMode(QAbstractItemView::SingleSelection);
    table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    layout->addWidget(table, 1);
    auto* buttons = new QHBoxLayout;
    layout->addLayout(buttons);

    QJsonArray issues;
    const auto current = [&]() -> QJsonObject {
        const int row = table->currentRow();
        return row >= 0 && row < issues.size() ? issues[row].toObject() : QJsonObject();
    };
    auto refresh = [&] {
        const QJsonObject r = bridge("list_issues");
        issues = r.value("issues").toArray();
        table->setRowCount(issues.size());
        for (int i = 0; i < issues.size(); ++i) {
            const QJsonObject issue = issues[i].toObject();
            auto* title = new QTableWidgetItem(issue.value("title").toString());
            title->setData(Qt::UserRole, issue.value("id").toString());
            title->setToolTip(issue.value("description").toString());
            table->setItem(i, 0, title);
            table->setItem(i, 1, new QTableWidgetItem(issue.value("status").toString()));
            table->setItem(i, 2, new QTableWidgetItem(issue.value("priority").toString()));
            table->setItem(i, 3, new QTableWidgetItem(issue.value("assigned_to").toString()));
        }
        if (table->rowCount())
            table->selectRow(0);
    };
    refresh();

    auto button = [&](const QString& text) {
        auto* b = new QPushButton(text, &dialog);
        buttons->addWidget(b);
        return b;
    };
    auto editIssue = [&](const QJsonObject& issue, bool creating) {
        QDialog sub(&dialog);
        sub.setWindowTitle(creating ? tr("New issue") : tr("Edit issue"));
        auto* form = new QFormLayout(&sub);
        auto* title = new QLineEdit(issue.value("title").toString(), &sub);
        auto* description = new QPlainTextEdit(issue.value("description").toString(), &sub);
        description->setMinimumSize(420, 140);
        auto* status = new QComboBox(&sub);
        for (const char* s : {"Open", "In Progress", "Resolved", "Closed"})
            status->addItem(tr(s), QString::fromLatin1(s));
        status->setCurrentIndex(std::max(0, status->findData(issue.value("status").toString())));
        auto* priority = new QComboBox(&sub);
        for (const char* p : {"Low", "Normal", "High"})
            priority->addItem(tr(p), QString::fromLatin1(p));
        priority->setCurrentIndex(std::max(0, priority->findData(issue.value("priority").toString())));
        auto* assigned = new QLineEdit(issue.value("assigned_to").toString(), &sub);
        auto* useSelection = new QCheckBox(tr("Use the current selection as the viewpoint"), &sub);
        useSelection->setChecked(!m_selection.isEmpty() && creating);
        form->addRow(tr("Title:"), title);
        form->addRow(tr("Description:"), description);
        form->addRow(tr("Status:"), status);
        form->addRow(tr("Priority:"), priority);
        form->addRow(tr("Assigned to:"), assigned);
        form->addRow(useSelection);
        auto* ok = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &sub);
        form->addRow(ok);
        connect(ok, &QDialogButtonBox::accepted, &sub, &QDialog::accept);
        connect(ok, &QDialogButtonBox::rejected, &sub, &QDialog::reject);
        if (sub.exec() != QDialog::Accepted)
            return;
        if (title->text().trimmed().isEmpty()) {
            showError(tr("Issues"), tr("An issue needs a title"));
            return;
        }
        QJsonObject values{{"title", title->text().trimmed()},
            {"description", description->toPlainText()}, {"status", status->currentData().toString()},
            {"priority", priority->currentData().toString()}, {"assigned_to", assigned->text().trimmed()}};
        if (useSelection->isChecked()) {
            QJsonArray components;
            for (const QString& guid : m_selection)
                components.append(guid);
            values.insert("viewpoint", QJsonObject{{"components", components}});
        }
        const QJsonObject r = creating
            ? bridge("create_issue", {QString::fromUtf8(QJsonDocument(values).toJson(QJsonDocument::Compact))})
            : bridge("update_issue", {issue.value("id").toString(),
                  QString::fromUtf8(QJsonDocument(values).toJson(QJsonDocument::Compact))});
        if (!r.value("ok").toBool()) {
            showError(tr("Issues"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    };

    auto* add = button(tr("New..."));
    auto* edit = button(tr("Edit..."));
    auto* showViewpoint = button(tr("Show viewpoint"));
    auto* comment = button(tr("Comment..."));
    auto* remove = button(tr("Delete"));
    auto* import = button(tr("Import BCF..."));
    auto* exportBcf = button(tr("Export BCF..."));
    buttons->addStretch(1);
    auto* close = button(tr("Close"));
    connect(add, &QPushButton::clicked, &dialog, [&] { editIssue(QJsonObject(), true); });
    connect(edit, &QPushButton::clicked, &dialog, [&] {
        if (current().isEmpty())
            return;
        editIssue(current(), false);
    });
    connect(table, &QTableWidget::itemDoubleClicked, &dialog, [&](QTableWidgetItem*) {
        if (!current().isEmpty())
            editIssue(current(), false);
    });
    connect(showViewpoint, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject issue = current();
        if (issue.isEmpty())
            return;
        const QJsonObject r = bridge("issue_viewpoint", {issue.value("id").toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Issues"), r.value("error").toString());
            return;
        }
        const QJsonObject camera = r.value("camera").toObject();
        const auto vec = [](const QJsonArray& a, std::array<double, 3> fallback) {
            return a.size() == 3 ? std::array<double, 3>{a[0].toDouble(), a[1].toDouble(), a[2].toDouble()}
                                 : fallback;
        };
        const auto eye = vec(camera.value("eye").toArray(), {0, 0, 0});
        const auto target = vec(camera.value("target").toArray(), {0, 0, 0});
        const auto up = vec(camera.value("up").toArray(), {0, 0, 1});
        if (!camera.isEmpty()) {
            if (m_viewport->isPlanView())
                m_viewport->set3DView();
            m_viewport->setCamera(gp_Pnt(eye[0], eye[1], eye[2]), gp_Pnt(target[0], target[1], target[2]),
                gp_Dir(up[0], up[1], up[2]), camera.value("type").toString() == QLatin1String("perspective"),
                camera.value("fov").toDouble(60.0), camera.value("scale").toDouble(1.0));
        }
        QStringList components;
        for (const auto& value : r.value("components").toArray())
            components << value.toString();
        if (!components.isEmpty()) {
            m_viewport->selectGuids(components);
            setSelection(components);
        }
        m_status->showMessage(tr("Viewpoint of \"%1\"").arg(issue.value("title").toString()));
    });
    connect(comment, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject issue = current();
        if (issue.isEmpty())
            return;
        bool ok = false;
        const QString text = QInputDialog::getMultiLineText(&dialog, tr("Comment"),
            tr("Comment on \"%1\":").arg(issue.value("title").toString()), QString(), &ok);
        if (!ok || text.trimmed().isEmpty())
            return;
        const QJsonObject r = bridge("add_comment", {issue.value("id").toString(), text});
        if (!r.value("ok").toBool()) {
            showError(tr("Issues"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    connect(remove, &QPushButton::clicked, &dialog, [&] {
        const QJsonObject issue = current();
        if (issue.isEmpty())
            return;
        if (QMessageBox::question(&dialog, tr("Delete issue"),
                tr("Delete \"%1\"?").arg(issue.value("title").toString())) != QMessageBox::Yes)
            return;
        const QJsonObject r = bridge("delete_issue", {issue.value("id").toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Issues"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    connect(import, &QPushButton::clicked, &dialog, [&] {
        const QString path = QFileDialog::getOpenFileName(&dialog, tr("Import BCF"), QString(),
            tr("BCF files (*.bcfzip *.bcf);;All files (*)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("import_bcf", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Issues"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
        m_status->showMessage(tr("BCF imported: %1 added, %2 updated")
            .arg(r.value("added").toInt()).arg(r.value("updated").toInt()));
    });
    connect(exportBcf, &QPushButton::clicked, &dialog, [&] {
        QString path = QFileDialog::getSaveFileName(&dialog, tr("Export BCF"), QString(),
            tr("BCF files (*.bcfzip)"));
        if (path.isEmpty())
            return;
        if (!path.endsWith(QLatin1String(".bcfzip"), Qt::CaseInsensitive))
            path += QStringLiteral(".bcfzip");
        const QJsonObject r = bridge("export_bcf", {path});
        if (!r.value("ok").toBool()) {
            showError(tr("Issues"), r.value("error").toString());
            return;
        }
        m_status->showMessage(tr("BCF exported: %n issue(s)", nullptr, r.value("topics").toInt()));
    });
    connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
    dialog.exec();
}

void MainWindow::gradeToPointCommand()
{
    // W7.3: flatten a circular area of a terrain to a target elevation.
    const QJsonArray terrains = bridge("list_terrains").value("terrains").toArray();
    if (terrains.isEmpty()) {
        showError(tr("Grade to a point"), tr("Create a terrain first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Grade to a point"));
    auto* form = new QFormLayout(&dialog);
    auto* terrain = new QComboBox(&dialog);
    terrain->setObjectName(QStringLiteral("gradeTerrain"));
    for (const QJsonValue& v : terrains) {
        const QJsonObject t = v.toObject();
        terrain->addItem(t.value("name").toString(), t.value("guid").toString());
    }
    auto* x = new LengthSpinBox(&dialog);
    x->setObjectName(QStringLiteral("gradeX"));
    x->setRange(-1e6, 1e6);
    auto* y = new LengthSpinBox(&dialog);
    y->setObjectName(QStringLiteral("gradeY"));
    y->setRange(-1e6, 1e6);
    auto* z = new LengthSpinBox(&dialog);
    z->setObjectName(QStringLiteral("gradeZ"));
    z->setRange(-1000.0, 1000.0);
    auto* radius = new LengthSpinBox(&dialog);
    radius->setObjectName(QStringLiteral("gradeRadius"));
    radius->setRange(0.05, 1000.0);
    radius->setValue(3.0);
    form->addRow(tr("Terrain:"), terrain);
    form->addRow(tr("X:"), x);
    form->addRow(tr("Y:"), y);
    form->addRow(tr("Target elevation:"), z);
    form->addRow(tr("Radius:"), radius);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("grade_to_point",
        {terrain->currentData().toString(), QString::number(x->value(), 'g', 17),
         QString::number(y->value(), 'g', 17), QString::number(z->value(), 'g', 17),
         QString::number(radius->value(), 'g', 17)});
    if (!r.value("ok").toBool()) {
        showError(tr("Grade to a point"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Terrain graded to %1 m").arg(z->value()));
}

void MainWindow::gradeToLineCommand()
{
    const QJsonArray terrains = bridge("list_terrains").value("terrains").toArray();
    if (terrains.isEmpty()) {
        showError(tr("Grade to a line"), tr("Create a terrain first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Grade to a line"));
    auto* form = new QFormLayout(&dialog);
    auto* terrain = new QComboBox(&dialog);
    for (const QJsonValue& v : terrains) {
        const QJsonObject t = v.toObject();
        terrain->addItem(t.value("name").toString(), t.value("guid").toString());
    }
    auto length = [&](double value) {
        auto* box = new LengthSpinBox(&dialog);
        box->setRange(-1e6, 1e6);
        box->setValue(value);
        return box;
    };
    auto* x1 = length(0.0);
    auto* y1 = length(0.0);
    auto* x2 = length(10.0);
    auto* y2 = length(0.0);
    auto* z = new LengthSpinBox(&dialog);
    z->setRange(-1000.0, 1000.0);
    auto* width = new LengthSpinBox(&dialog);
    width->setRange(0.1, 100.0);
    width->setValue(3.0);
    form->addRow(tr("Terrain:"), terrain);
    form->addRow(tr("Start X:"), x1);
    form->addRow(tr("Start Y:"), y1);
    form->addRow(tr("End X:"), x2);
    form->addRow(tr("End Y:"), y2);
    form->addRow(tr("Target elevation:"), z);
    form->addRow(tr("Width:"), width);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("grade_to_line",
        {terrain->currentData().toString(), QString::number(x1->value(), 'g', 17),
         QString::number(y1->value(), 'g', 17), QString::number(x2->value(), 'g', 17),
         QString::number(y2->value(), 'g', 17), QString::number(z->value(), 'g', 17),
         QString::number(width->value(), 'g', 17)});
    if (!r.value("ok").toBool()) {
        showError(tr("Grade to a line"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Terrain corridor graded to %1 m").arg(z->value()));
}

void MainWindow::slopeArrowCommand()
{
    const QJsonArray terrains = bridge("list_terrains").value("terrains").toArray();
    if (terrains.isEmpty()) {
        showError(tr("Slope arrow"), tr("Create a terrain first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Slope arrow"));
    auto* form = new QFormLayout(&dialog);
    auto* terrain = new QComboBox(&dialog);
    for (const QJsonValue& v : terrains) {
        const QJsonObject t = v.toObject();
        terrain->addItem(t.value("name").toString(), t.value("guid").toString());
    }
    auto* x = new LengthSpinBox(&dialog);
    x->setRange(-1e6, 1e6);
    auto* y = new LengthSpinBox(&dialog);
    y->setRange(-1e6, 1e6);
    form->addRow(tr("Terrain:"), terrain);
    form->addRow(tr("X:"), x);
    form->addRow(tr("Y:"), y);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("slope_arrow",
        {terrain->currentData().toString(), m_levels->activeStorey(),
         QString::number(x->value(), 'g', 17), QString::number(y->value(), 'g', 17)});
    if (!r.value("ok").toBool()) {
        showError(tr("Slope arrow"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Slope arrow created"));
}

void MainWindow::subregionsCommand()
{
    // W7.2: named terrain regions with material, offset and cut/fill.
    const QJsonArray terrains = bridge("list_terrains").value("terrains").toArray();
    if (terrains.isEmpty()) {
        showError(tr("Terrain subregions"), tr("Create a terrain first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Terrain subregions"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* terrain = new QComboBox(&dialog);
    terrain->setObjectName(QStringLiteral("subregionTerrain"));
    for (const QJsonValue& v : terrains) {
        const QJsonObject t = v.toObject();
        terrain->addItem(t.value("name").toString(), t.value("guid").toString());
    }
    layout->addWidget(terrain);
    auto* list = new QListWidget(&dialog);
    list->setObjectName(QStringLiteral("subregionList"));
    layout->addWidget(list);
    auto refresh = [this, list, terrain] {
        list->clear();
        const QJsonObject data = bridge("subregions", {terrain->currentData().toString()});
        for (const QJsonValue& v : data.value("subregions").toArray()) {
            const QJsonObject s = v.toObject();
            auto* item = new QListWidgetItem(tr("%1  (%2 m², cut %3, fill %4)")
                .arg(s.value("name").toString())
                .arg(QString::number(s.value("area").toDouble(), 'f', 2))
                .arg(QString::number(s.value("cut").toDouble(), 'f', 2))
                .arg(QString::number(s.value("fill").toDouble(), 'f', 2)), list);
            item->setData(Qt::UserRole, s.value("id").toString());
        }
    };
    refresh();
    connect(terrain, &QComboBox::currentIndexChanged, this, [refresh](int) { refresh(); });
    auto* row = new QHBoxLayout;
    auto* add = new QPushButton(tr("New from selection..."), &dialog);
    add->setObjectName(QStringLiteral("subregionNew"));
    auto* split = new QPushButton(tr("Split mesh"), &dialog);
    split->setObjectName(QStringLiteral("subregionSplit"));
    split->setToolTip(tr("Refine the mesh along the region boundary and apply its offset"));
    auto* remove = new QPushButton(tr("Delete"), &dialog);
    remove->setObjectName(QStringLiteral("subregionDelete"));
    row->addWidget(add);
    row->addWidget(split);
    row->addWidget(remove);
    layout->addLayout(row);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    layout->addWidget(buttons);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(add, &QPushButton::clicked, &dialog, [this, terrain, refresh] {
        if (m_selection.isEmpty()) {
            m_status->showMessage(tr("Select a closed polyline first"));
            return;
        }
        const QJsonObject data = bridge("annotations", {m_levels->activeStorey()});
        QJsonArray points;
        for (const QJsonValue& v : data.value("annotations").toArray()) {
            const QJsonObject a = v.toObject();
            if (a.value("guid").toString() != m_selection.first())
                continue;
            for (const QJsonValue& p : a.value("points").toArray()) {
                const QJsonArray xy = p.toArray();
                points.append(QJsonArray{xy.at(0).toDouble(), xy.at(1).toDouble()});
            }
        }
        if (points.size() < 3) {
            m_status->showMessage(tr("Select a closed polyline or fill first"));
            return;
        }
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("Subregion"), tr("Subregion name:"),
            QLineEdit::Normal, tr("Subregion"), &ok).trimmed();
        if (!ok || name.isEmpty())
            return;
        const QString material = QInputDialog::getText(this, tr("Subregion"), tr("Material:"),
            QLineEdit::Normal, QString(), &ok).trimmed();
        if (!ok)
            return;
        const double offset = QInputDialog::getDouble(this, tr("Subregion"), tr("Offset:"),
            0.0, -100.0, 100.0, 2, &ok);
        if (!ok)
            return;
        const QJsonObject r = bridge("create_subregion",
            {terrain->currentData().toString(),
             QString::fromUtf8(QJsonDocument(points).toJson(QJsonDocument::Compact)),
             name, material, QString::number(offset, 'g', 17)});
        if (!r.value("ok").toBool()) {
            showError(tr("Terrain subregions"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    connect(split, &QPushButton::clicked, &dialog, [this, list, terrain, refresh] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("split_subregion",
            {terrain->currentData().toString(), item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Terrain subregions"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
        m_status->showMessage(tr("Mesh split along the subregion boundary"));
    });
    connect(remove, &QPushButton::clicked, &dialog, [this, list, terrain, refresh] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("delete_subregion",
            {terrain->currentData().toString(), item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Terrain subregions"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    dialog.exec();
}

void MainWindow::sitePlanCommand()
{
    // W7.4: contours, property lines and a north arrow on a worksheet.
    const QJsonArray terrains = bridge("list_terrains").value("terrains").toArray();
    if (terrains.isEmpty()) {
        showError(tr("Site plan"), tr("Create a terrain first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Site plan"));
    auto* form = new QFormLayout(&dialog);
    auto* name = new QLineEdit(tr("Site Plan"), &dialog);
    name->setObjectName(QStringLiteral("sitePlanName"));
    auto* terrain = new QComboBox(&dialog);
    terrain->setObjectName(QStringLiteral("sitePlanTerrain"));
    for (const QJsonValue& v : terrains) {
        const QJsonObject t = v.toObject();
        terrain->addItem(t.value("name").toString(), t.value("guid").toString());
    }
    auto* interval = new QDoubleSpinBox(&dialog);
    interval->setObjectName(QStringLiteral("sitePlanInterval"));
    interval->setRange(0.01, 100.0);
    interval->setDecimals(2);
    interval->setValue(0.5);
    interval->setSuffix(tr(" m"));
    auto* spots = new QCheckBox(tr("Spot levels"), &dialog);
    spots->setObjectName(QStringLiteral("sitePlanSpots"));
    auto* spotSpacing = new QDoubleSpinBox(&dialog);
    spotSpacing->setObjectName(QStringLiteral("sitePlanSpotSpacing"));
    spotSpacing->setRange(1.0, 100.0);
    spotSpacing->setDecimals(1);
    spotSpacing->setValue(5.0);
    spotSpacing->setSuffix(tr(" m"));
    spotSpacing->setEnabled(false);
    connect(spots, &QCheckBox::toggled, spotSpacing, &QWidget::setEnabled);
    form->addRow(tr("Name:"), name);
    form->addRow(tr("Terrain:"), terrain);
    form->addRow(tr("Contour interval:"), interval);
    form->addRow(spots, spotSpacing);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("create_site_plan",
        {name->text().trimmed(), terrain->currentData().toString(),
         QString::number(interval->value()),
         spots->isChecked() ? QString::number(spotSpacing->value()) : QStringLiteral("0")});
    if (!r.value("ok").toBool()) {
        showError(tr("Site plan"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    openPlanTab(r.value("guid").toString());
    m_status->showMessage(tr("Site plan created"));
}

void MainWindow::parcelsCommand()
{
    // W7.1: closed property lines with area, perimeter and bearings.
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Property lines"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* list = new QListWidget(&dialog);
    list->setObjectName(QStringLiteral("parcelList"));
    layout->addWidget(list);
    auto refresh = [this, list] {
        list->clear();
        for (const QJsonValue& v : bridge("parcels").value("parcels").toArray()) {
            const QJsonObject p = v.toObject();
            auto* item = new QListWidgetItem(tr("%1  (%2 m², %3 m)")
                .arg(p.value("name").toString())
                .arg(QString::number(p.value("area").toDouble(), 'f', 2))
                .arg(QString::number(p.value("perimeter").toDouble(), 'f', 2)), list);
            item->setData(Qt::UserRole, p.value("guid").toString());
        }
    };
    refresh();
    auto* row = new QHBoxLayout;
    auto* fromSelection = new QPushButton(tr("From selection..."), &dialog);
    fromSelection->setObjectName(QStringLiteral("parcelFromSelection"));
    auto* tag = new QPushButton(tr("Tag"), &dialog);
    tag->setObjectName(QStringLiteral("parcelTag"));
    auto* remove = new QPushButton(tr("Delete"), &dialog);
    remove->setObjectName(QStringLiteral("parcelDelete"));
    auto* boundary = new QPushButton(tr("Site boundary"), &dialog);
    boundary->setObjectName(QStringLiteral("parcelBoundary"));
    boundary->setToolTip(tr("Use the selected parcel as the IFC site boundary"));
    auto* clearBoundary = new QPushButton(tr("Clear boundary"), &dialog);
    clearBoundary->setObjectName(QStringLiteral("parcelClearBoundary"));
    row->addWidget(fromSelection);
    row->addWidget(tag);
    row->addWidget(boundary);
    row->addWidget(clearBoundary);
    row->addWidget(remove);
    layout->addLayout(row);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    layout->addWidget(buttons);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(boundary, &QPushButton::clicked, &dialog, [this, list] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("set_site_boundary", {item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Site boundary"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Parcel set as the site boundary"));
    });
    connect(clearBoundary, &QPushButton::clicked, &dialog, [this] {
        const QJsonObject r = bridge("clear_site_boundary", {});
        if (!r.value("ok").toBool()) {
            showError(tr("Site boundary"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Site boundary cleared"));
    });
    connect(fromSelection, &QPushButton::clicked, &dialog, [this, refresh] {
        if (m_selection.isEmpty()) {
            m_status->showMessage(tr("Select a closed polyline first"));
            return;
        }
        const QJsonObject data = bridge("annotations", {m_levels->activeStorey()});
        QJsonArray points;
        for (const QJsonValue& v : data.value("annotations").toArray()) {
            const QJsonObject a = v.toObject();
            if (a.value("guid").toString() != m_selection.first())
                continue;
            for (const QJsonValue& p : a.value("points").toArray()) {
                const QJsonArray xy = p.toArray();
                points.append(QJsonArray{xy.at(0).toDouble(), xy.at(1).toDouble(),
                                         m_levels->activeElevation()});
            }
        }
        if (points.size() < 3) {
            m_status->showMessage(tr("Select a closed polyline or fill first"));
            return;
        }
        bool ok = false;
        const QString name = QInputDialog::getText(this, tr("Property line"), tr("Name:"),
            QLineEdit::Normal, tr("Parcel"), &ok).trimmed();
        if (!ok || name.isEmpty())
            return;
        const QJsonObject r = bridge("create_parcel",
            {QString::fromUtf8(QJsonDocument(points).toJson(QJsonDocument::Compact)), name});
        if (!r.value("ok").toBool()) {
            showError(tr("Property lines"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    connect(tag, &QPushButton::clicked, &dialog, [this, list] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        QJsonArray points;
        for (const QJsonValue& v : bridge("parcels").value("parcels").toArray()) {
            const QJsonObject p = v.toObject();
            if (p.value("guid").toString() == item->data(Qt::UserRole).toString())
                points = p.value("points").toArray();
        }
        if (points.isEmpty())
            return;
        double x = 0.0, y = 0.0;
        for (const QJsonValue& v : points) {
            const QJsonArray p = v.toArray();
            x += p.at(0).toDouble();
            y += p.at(1).toDouble();
        }
        x /= points.size();
        y /= points.size();
        const QJsonObject r = bridge("create_parcel_tag",
            {item->data(Qt::UserRole).toString(), QString::number(x, 'g', 17),
             QString::number(y, 'g', 17)});
        if (!r.value("ok").toBool()) {
            showError(tr("Property lines"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Parcel tagged"));
    });
    connect(remove, &QPushButton::clicked, &dialog, [this, list, refresh] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("delete_parcel", {item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Property lines"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        refresh();
    });
    dialog.exec();
}

void MainWindow::terrainDialog()
{
    const QJsonArray storeys = bridge("storeys").value("storeys").toArray();
    if (storeys.isEmpty()) {
        showError(tr("Terrain"), tr("The model has no level to put the terrain on"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Terrain"));
    auto* form = new QFormLayout(&dialog);
    auto* level = new QComboBox(&dialog);
    for (const auto& v : storeys)
        level->addItem(v.toObject().value("name").toString(), v.toObject().value("guid").toString());
    auto* source = new QComboBox(&dialog);
    source->addItem(tr("Survey points"), QStringLiteral("points"));
    source->addItem(tr("Contour polylines"), QStringLiteral("contours"));
    auto* name = new QLineEdit(tr("Terrain"), &dialog);
    auto* spacing = new LengthSpinBox(&dialog);
    spacing->setRange(0.01, 1000.0);
    spacing->setValue(2.0);
    auto* points = new QPlainTextEdit(&dialog);
    points->setPlaceholderText(tr("One point per line: x, y, z (metres).\nContours: a blank line between polylines."));
    points->setMinimumSize(420, 220);
    form->addRow(tr("Level:"), level);
    form->addRow(tr("From:"), source);
    form->addRow(tr("Name:"), name);
    form->addRow(tr("Contour spacing:"), spacing);
    form->addRow(tr("Points:"), points);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;

    const auto parse = [](const QString& text, bool contours) {
        QJsonArray all;
        QJsonArray current;
        for (const QString& raw : text.split(QLatin1Char('\n'))) {
            const QString line = raw.trimmed();
            if (line.isEmpty()) {
                if (contours && !current.isEmpty()) {
                    all.append(current);
                    current = QJsonArray();
                }
                continue;
            }
            const QStringList parts = line.split(QRegularExpression(QStringLiteral("[,;\\s]+")), Qt::SkipEmptyParts);
            if (parts.size() < 2)
                return QJsonArray();
            QJsonArray point;
            for (int i = 0; i < 3; ++i) {
                bool ok = false;
                const double value = i < parts.size() ? parts[i].toDouble(&ok) : 0.0;
                if (i < parts.size() && !ok)
                    return QJsonArray();
                point.append(value);
            }
            current.append(point);
        }
        if (contours) {
            if (!current.isEmpty())
                all.append(current);
            return all;
        }
        return current;
    };
    const bool contours = source->currentData().toString() == QLatin1String("contours");
    const QJsonArray data = parse(points->toPlainText(), contours);
    if (data.isEmpty() || (!contours && data.size() < 3) || (contours && data.size() < 2)) {
        showError(tr("Terrain"), tr("Enter at least three points (or two contours) as x, y, z"));
        return;
    }
    QJsonObject options{{"name", name->text().trimmed()}};
    if (contours)
        options.insert("spacing", spacing->value());
    const QJsonObject r = bridge(contours ? "create_terrain_from_contours" : "create_terrain",
        {level->currentData().toString(),
         QString::fromUtf8(QJsonDocument(data).toJson(QJsonDocument::Compact)),
         QString::fromUtf8(QJsonDocument(options).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Terrain"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Terrain created: %n triangle(s)", nullptr, r.value("triangles").toInt()));
    if (r.value("guid").isString()) {
        m_viewport->selectGuids({r.value("guid").toString()});
        setSelection({r.value("guid").toString()});
    }
}

void MainWindow::georefDialog()
{
    const QJsonObject current = bridge("georef_state");
    if (!current.value("ok").toBool()) {
        showError(tr("Georeferencing"), current.value("error").toString());
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Georeferencing"));
    auto* form = new QFormLayout(&dialog);
    auto spin = [&](double lo, double hi, double value, int decimals) {
        auto* box = new QDoubleSpinBox(&dialog);
        box->setRange(lo, hi);
        box->setDecimals(decimals);
        box->setValue(value);
        return box;
    };
    const QJsonObject crs = current.value("crs").toObject();
    QDoubleSpinBox* east = spin(-1e9, 1e9, current.value("eastings").toDouble(), 3);
    QDoubleSpinBox* north = spin(-1e9, 1e9, current.value("northings").toDouble(), 3);
    QDoubleSpinBox* height = spin(-1e6, 1e6, current.value("height").toDouble(), 3);
    QDoubleSpinBox* rotation = spin(-360, 360, current.value("rotation").toDouble(), 3);
    QDoubleSpinBox* scale = spin(0.000001, 1000, current.value("scale").toDouble(1.0), 6);
    QDoubleSpinBox* trueNorth = spin(-360, 360, current.value("true_north").toDouble(0.0), 3);
    auto* crsName = new QLineEdit(crs.value("name").toString(), &dialog);
    auto* datum = new QLineEdit(crs.value("geodetic_datum").toString(), &dialog);
    auto* projection = new QLineEdit(crs.value("map_projection").toString(), &dialog);
    auto* zone = new QLineEdit(crs.value("map_zone").toString(), &dialog);
    for (QLineEdit* field : {crsName, datum, projection, zone})
        field->setMinimumWidth(240);
    form->addRow(tr("Easting (m):"), east);
    form->addRow(tr("Northing (m):"), north);
    form->addRow(tr("Height (m):"), height);
    form->addRow(tr("Rotation (degrees):"), rotation);
    form->addRow(tr("Scale:"), scale);
    form->addRow(tr("True north (degrees):"), trueNorth);
    form->addRow(tr("CRS name:"), crsName);
    form->addRow(tr("Geodetic datum:"), datum);
    form->addRow(tr("Map projection:"), projection);
    form->addRow(tr("Map zone:"), zone);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    auto* clear = new QPushButton(tr("Clear"), &dialog);
    buttons->addButton(clear, QDialogButtonBox::ResetRole);
    lockProtected(dialog, QStringLiteral("project"));
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(clear, &QPushButton::clicked, &dialog, [this, &dialog] {
        const QJsonObject r = bridge("clear_georeferencing");
        if (!r.value("ok").toBool()) {
            showError(tr("Georeferencing"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        dialog.accept();
    });
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject values{
        {"eastings", east->value()}, {"northings", north->value()}, {"height", height->value()},
        {"rotation", rotation->value()}, {"scale", scale->value()}, {"true_north", trueNorth->value()},
        {"crs_name", crsName->text().trimmed()}, {"geodetic_datum", datum->text().trimmed()},
        {"map_projection", projection->text().trimmed()}, {"map_zone", zone->text().trimmed()}};
    const QJsonObject r = bridge("set_georeferencing",
        {QString::fromUtf8(QJsonDocument(values).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Georeferencing"), r.value("error").toString());
        return;
    }
    afterEdit(r);
}

void MainWindow::projectInfoDialog()
{
    const QJsonObject current = bridge("project_info");
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Project info"));
    auto* form = new QFormLayout(&dialog);
    QLineEdit* fields[4];
    const char* keys[4] = {"number", "name", "client", "address"};
    const QString labels[4] = {tr("Project number:"), tr("Project name:"), tr("Client:"), tr("Address:")};
    for (int i = 0; i < 4; ++i) {
        fields[i] = new QLineEdit(current.value(QLatin1String(keys[i])).toString(), &dialog);
        fields[i]->setMinimumWidth(320);
        form->addRow(labels[i], fields[i]);
    }
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    lockProtected(dialog, QStringLiteral("project"));
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject info;
    for (int i = 0; i < 4; ++i)
        info.insert(QLatin1String(keys[i]), fields[i]->text().trimmed());
    setProjectInfo(info);
}

// ---------------------------------------------------------------- everyday editing (Slice 17)

void MainWindow::afterCopy(const QJsonObject& result)
{
    afterEdit(result);
    QStringList copies;
    for (const auto& v : result.value("guids").toArray())
        copies << v.toString();
    if (!copies.isEmpty()) {
        m_viewport->selectGuids(copies);
        setSelection(copies);
    }
}

bool MainWindow::copySelection(QPointF delta)
{
    if (m_selection.isEmpty())
        return false;
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("copy_elements", {jsonList(m_selection), num(delta.x()), num(delta.y()), QStringLiteral("0"), QString()});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not copy: %1").arg(r.value("error").toString()));
        return false;
    }
    afterCopy(r);
    return true;
}

void MainWindow::copyToClipboard()
{
    m_clipboard = m_selection;
    m_clipboardSource = m_path; // D193: paste in another project brings types and materials
    m_status->showMessage(tr("%n element(s) copied", nullptr, int(m_clipboard.size())));
}

bool MainWindow::paste()
{
    if (m_clipboard.isEmpty())
        return false;
    if (!m_clipboardSource.isEmpty() && m_clipboardSource != m_path) { // D193: another project
        const QJsonObject r = bridge("paste_from_project",
            {m_clipboardSource, jsonList(m_clipboard), m_levels->activeStorey()});
        if (!r.value("ok").toBool()) {
            m_status->showMessage(tr("Could not paste: %1").arg(r.value("error").toString()));
            return false;
        }
        afterCopy(r);
        m_status->showMessage(tr("Pasted from %1").arg(QFileInfo(m_clipboardSource).fileName()));
        return true;
    }
    const QJsonObject r = bridge("copy_elements", {jsonList(m_clipboard), QStringLiteral("0"), QStringLiteral("0"),
        QStringLiteral("0"), m_levels->activeStorey()});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not paste: %1").arg(r.value("error").toString()));
        return false;
    }
    afterCopy(r);
    m_status->showMessage(tr("Pasted; drag the copies where they go"));
    return true;
}

bool MainWindow::duplicateSelection()
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("duplicate_elements", {jsonList(m_selection)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not duplicate: %1").arg(r.value("error").toString()));
        return false;
    }
    afterCopy(r);
    return true;
}

bool MainWindow::mirrorSelection(QPointF a, QPointF b, bool copy)
{
    if (m_selection.isEmpty())
        return false;
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("mirror_elements", {jsonList(m_selection), num(a.x()), num(a.y()), num(b.x()), num(b.y()),
        copy ? QStringLiteral("1") : QStringLiteral("0")});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not mirror: %1").arg(r.value("error").toString()));
        return false;
    }
    if (copy)
        afterCopy(r);
    else
        afterEdit(r);
    return true;
}

bool MainWindow::multiplySelection(const QString& kind, const QJsonObject& params)
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("array_elements", {jsonList(m_selection), kind,
        QString::fromUtf8(QJsonDocument(params).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not multiply: %1").arg(r.value("error").toString()));
        return false;
    }
    afterCopy(r);
    return true;
}

bool MainWindow::offsetSelection(double distance)
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("offset_elements", {jsonList(m_selection), QString::number(distance, 'g', 17)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not offset: %1").arg(r.value("error").toString()));
        return false;
    }
    if (r.value("guids").toArray().isEmpty())
        afterEdit(r);
    else
        afterCopy(r);
    return true;
}

void MainWindow::multiplyDialog()
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select what to multiply first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Multiply"));
    auto* form = new QFormLayout(&dialog);
    auto* kind = new QComboBox(&dialog);
    kind->addItem(tr("Linear (move each copy by a distance)"), QStringLiteral("linear"));
    kind->addItem(tr("Polar (rotate each copy around a centre)"), QStringLiteral("polar"));
    kind->addItem(tr("Rectangular (a grid of copies)"), QStringLiteral("rectangular"));
    auto spin = [&](double lo, double hi, double value, int decimals) {
        auto* b = new QDoubleSpinBox(&dialog);
        b->setRange(lo, hi);
        b->setDecimals(decimals);
        b->setValue(value);
        return b;
    };
    auto* count = new QSpinBox(&dialog);
    count->setRange(1, 1000);
    count->setValue(3);
    auto* nx = new QSpinBox(&dialog);
    nx->setRange(1, 1000);
    nx->setValue(2);
    auto* ny = new QSpinBox(&dialog);
    ny->setRange(1, 1000);
    ny->setValue(2);
    auto length = [&](double lo, double hi, double value) {
        auto* b = new LengthSpinBox(&dialog);
        b->setRange(lo, hi);
        b->setValue(value);
        return b;
    };
    QDoubleSpinBox *dx = length(-1e4, 1e4, 1.0), *dy = length(-1e4, 1e4, 0.0);
    QDoubleSpinBox *cx = length(-1e5, 1e5, 0.0), *cy = length(-1e5, 1e5, 0.0), *angle = spin(-360, 360, 90, 2);
    form->addRow(tr("Kind:"), kind);
    form->addRow(tr("Number of copies:"), count);
    form->addRow(tr("Copies in X (grid):"), nx);
    form->addRow(tr("Copies in Y (grid):"), ny);
    form->addRow(tr("Distance X:"), dx);
    form->addRow(tr("Distance Y:"), dy);
    form->addRow(tr("Centre X:"), cx);
    form->addRow(tr("Centre Y:"), cy);
    form->addRow(tr("Angle per copy (degrees):"), angle);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QString mode = kind->currentData().toString();
    if (mode == QLatin1String("linear"))
        multiplySelection(QStringLiteral("linear"), {{"dx", dx->value()}, {"dy", dy->value()}, {"count", count->value()}});
    else if (mode == QLatin1String("rectangular"))
        multiplySelection(QStringLiteral("rectangular"), {{"dx", dx->value()}, {"dy", dy->value()},
            {"nx", nx->value()}, {"ny", ny->value()}});
    else
        multiplySelection(QStringLiteral("polar"), {{"cx", cx->value()}, {"cy", cy->value()},
            {"angle", angle->value() * M_PI / 180.0}, {"count", count->value()}});
}

void MainWindow::alignDialog()
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select what to align first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Align"));
    auto* form = new QFormLayout(&dialog);
    auto* choice = new QComboBox(&dialog);
    choice->addItem(tr("Left edges (X)"), QStringList{QStringLiteral("x"), QStringLiteral("min")});
    choice->addItem(tr("Right edges (X)"), QStringList{QStringLiteral("x"), QStringLiteral("max")});
    choice->addItem(tr("Bottom edges (Y)"), QStringList{QStringLiteral("y"), QStringLiteral("min")});
    choice->addItem(tr("Top edges (Y)"), QStringList{QStringLiteral("y"), QStringLiteral("max")});
    choice->addItem(tr("Horizontal centres (X)"), QStringList{QStringLiteral("x"), QStringLiteral("center")});
    choice->addItem(tr("Vertical centres (Y)"), QStringList{QStringLiteral("y"), QStringLiteral("center")});
    choice->addItem(tr("Lowest point (Z)"), QStringList{QStringLiteral("z"), QStringLiteral("min")});
    choice->addItem(tr("Highest point (Z)"), QStringList{QStringLiteral("z"), QStringLiteral("max")});
    form->addRow(tr("Alignment:"), choice);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QStringList pair = choice->currentData().toStringList();
    const QJsonArray guids = QJsonArray::fromStringList(m_selection);
    const QJsonObject r = bridge("align_elements",
        {QString::fromUtf8(QJsonDocument(guids).toJson(QJsonDocument::Compact)), pair.value(0), pair.value(1)});
    if (!r.value("ok").toBool()) {
        showError(tr("Align"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Aligned %n element(s)", nullptr, r.value("changed").toArray().size()));
}

void MainWindow::ceilingDialog()
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select a slab or a closed loop of walls first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Ceiling"));
    auto* form = new QFormLayout(&dialog);
    auto* thickness = new LengthSpinBox(&dialog);
    thickness->setRange(0.01, 1.0);
    thickness->setValue(0.2);
    auto* offset = new LengthSpinBox(&dialog);
    offset->setRange(-10.0, 50.0);
    offset->setValue(2.7);
    form->addRow(tr("Thickness:"), thickness);
    form->addRow(tr("Underside above the level:"), offset);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonArray guids = QJsonArray::fromStringList(m_selection);
    const QJsonObject r = bridge("ceiling_from_selection", {
        QString::fromUtf8(QJsonDocument(guids).toJson(QJsonDocument::Compact)),
        QString::number(thickness->value(), 'g', 17), QString::number(offset->value(), 'g', 17)});
    if (!r.value("ok").toBool()) {
        showError(tr("Ceiling"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    setSelection({r.value("guid").toString()});
    m_status->showMessage(tr("Ceiling created"));
}

void MainWindow::elevateDialog()
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select what to elevate first"));
        return;
    }
    bool ok = false;
    const double delta = askLength(this, tr("Elevate"),
        tr("Distance up (+) or down (-):"), 0.3, -1000.0, 1000.0, &ok);
    if (!ok)
        return;
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("move_elements", {jsonList(m_selection), QStringLiteral("0"),
        QStringLiteral("0"), num(delta), QStringLiteral("0")});
    if (!r.value("ok").toBool()) {
        showError(tr("Elevate"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Elevated %n element(s)", nullptr, m_selection.size()));
}

void MainWindow::setSelectionLocked(bool locked)
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select what to lock first"));
        return;
    }
    const QJsonObject r = bridge("set_locked", {jsonList(m_selection),
        locked ? QStringLiteral("1") : QStringLiteral("0")});
    if (!r.value("ok").toBool()) {
        showError(locked ? tr("Lock selection") : tr("Unlock selection"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(locked ? tr("Selection locked") : tr("Selection unlocked"));
}

void MainWindow::groupSelection(bool ungroup)
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select what to group first"));
        return;
    }
    const QJsonObject r = ungroup
        ? bridge("ungroup_elements", {jsonList(m_selection)})
        : bridge("group_elements", {jsonList(m_selection), QString()});
    if (!r.value("ok").toBool()) {
        showError(ungroup ? tr("Ungroup") : tr("Group"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(ungroup ? tr("Selection ungrouped") : tr("Selection grouped"));
}

void MainWindow::overallDimensionDialog()
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select the elements to dimension"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Overall dimension"));
    auto* form = new QFormLayout(&dialog);
    auto* offset = new LengthSpinBox(&dialog);
    offset->setRange(0.0, 100.0);
    offset->setValue(0.8);
    auto* axis = new QComboBox(&dialog);
    axis->addItem(tr("Auto (longer side)"), QStringLiteral("auto"));
    axis->addItem(tr("Horizontal (X)"), QStringLiteral("x"));
    axis->addItem(tr("Vertical (Y)"), QStringLiteral("y"));
    form->addRow(tr("Distance outside the bounds:"), offset);
    form->addRow(tr("Measure:"), axis);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("overall_dimension", {
        jsonList(m_selection), QString::number(offset->value(), 'g', 17), axis->currentData().toString()});
    if (!r.value("ok").toBool()) {
        showError(tr("Overall dimension"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    setSelection({r.value("guid").toString()});
    m_status->showMessage(tr("Overall dimension added"));
}

void MainWindow::offsetDialog()
{
    if (DrawingView* view = draftingView(); view && !view->selectedMark().isEmpty()) { // D401
        startViewOffset(view, view->selectedMark());
        return;
    }
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select walls or slabs to offset first"));
        return;
    }
    bool ok = false;
    const double distance = askLength(this, tr("Offset"),
        tr("Distance: walls get a parallel copy to the left of their axis (negative: right); slabs grow (negative: shrink)"),
        0.5, -1000, 1000, &ok);
    if (ok)
        offsetSelection(distance);
}

bool MainWindow::filletSelection(double size, const QString& mode)
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("fillet_corners", {jsonList(m_selection), QString::number(size, 'g', 17), mode});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not fillet: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

void MainWindow::filletDialog()
{
    // D98: Archicad's Fillet/Chamfer for slab, polyline and fill corners.
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select slabs, polylines or fills, or the two walls of a corner, first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Fillet/Chamfer"));
    auto* form = new QFormLayout(&dialog);
    auto* mode = new QComboBox(&dialog);
    mode->setObjectName(QStringLiteral("filletMode"));
    mode->addItem(tr("Fillet (round)"), QStringLiteral("fillet"));
    mode->addItem(tr("Chamfer (cut)"), QStringLiteral("chamfer"));
    mode->setCurrentIndex(std::max(0, mode->findData(m_prefs.value(QStringLiteral("fillet_mode")).toString())));
    form->addRow(tr("Corners:"), mode);
    auto* size = new LengthSpinBox(&dialog);
    size->setObjectName(QStringLiteral("filletSize"));
    size->setRange(0.001, 1000.0);
    size->setValue(m_prefs.value(QStringLiteral("fillet_size")).toDouble(0.5));
    form->addRow(tr("Radius or distance:"), size);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    if (dialog.exec() != QDialog::Accepted)
        return;
    m_prefs.setValue(QStringLiteral("fillet_mode"), mode->currentData().toString());
    m_prefs.setValue(QStringLiteral("fillet_size"), size->value());
    m_prefs.save();
    filletSelection(size->value(), mode->currentData().toString());
}

void MainWindow::faceBuildCommand(const QString& kind)
{
    // W16.4: choose the element kind, then click a face.
    setTool(Tool::None);
    m_pendingFaceBuildKind = kind;
    m_faceBuildPick = true;
    m_viewport->setFacePickMode(true);
    m_viewport->setFocus();
    m_status->showMessage(tr("Click a face to create a %1").arg(kind));
}

void MainWindow::paintFaceCommand()
{
    // W12.5: choose a building material, then click a planar face.
    const QJsonObject state = bridge("materials_state");
    if (!state.value("ok").toBool()) {
        showError(tr("Paint face"), state.value("error").toString());
        return;
    }
    const QStringList names = buildingMaterialNames();
    if (names.isEmpty()) {
        showError(tr("Paint face"), tr("Add a building material first (Graphics > Materials)."));
        return;
    }
    bool ok = false;
    const QString material = QInputDialog::getItem(this, tr("Paint face"), tr("Material:"),
        names, 0, false, &ok);
    if (!ok || material.isEmpty())
        return;
    setTool(Tool::None);
    m_pendingPaintMaterial = material;
    m_paintFacePick = true;
    m_viewport->setFacePickMode(true);
    m_viewport->setFocus();
    m_status->showMessage(tr("Click a face to paint it with %1").arg(material));
}

void MainWindow::splitFaceCommand()
{
    // W12.5: two materials and an axis, then click a planar face.
    const QJsonObject state = bridge("materials_state");
    if (!state.value("ok").toBool()) {
        showError(tr("Split face"), state.value("error").toString());
        return;
    }
    QStringList names;
    for (const QJsonValue& v : state.value("materials").toArray()) {
        const QString name = v.toObject().value("name").toString();
        if (!name.isEmpty())
            names << name;
    }
    if (names.isEmpty()) {
        showError(tr("Split face"), tr("Add a building material first (Graphics > Materials)."));
        return;
    }
    bool ok = false;
    const QString materialA = QInputDialog::getItem(this, tr("Split face"), tr("First material:"),
        names, 0, false, &ok);
    if (!ok || materialA.isEmpty())
        return;
    const QString materialB = QInputDialog::getItem(this, tr("Split face"), tr("Second material:"),
        names, 0, false, &ok);
    if (!ok || materialB.isEmpty())
        return;
    const QString axis = QInputDialog::getItem(this, tr("Split face"), tr("Split axis:"),
        QStringList{QStringLiteral("X"), QStringLiteral("Y"), QStringLiteral("Z")}, 0, false, &ok);
    if (!ok || axis.isEmpty())
        return;
    setTool(Tool::None);
    m_pendingSplitMaterialA = materialA;
    m_pendingSplitMaterialB = materialB;
    m_splitAxis = axis;
    m_splitFacePick = true;
    m_viewport->setFacePickMode(true);
    m_viewport->setFocus();
    m_status->showMessage(tr("Click a face to split it along the %1 axis").arg(axis));
}

void MainWindow::createSketchCommand()
{
    // W16: a sketch is a worksheet at a chosen height. Level and horizontal face only in this slice.
    QJsonArray storeys = bridge("storeys").value("storeys").toArray();
    QString levelName;
    double levelZ = 0.0;
    bool haveLevel = false;
    if (!m_levels->activeIsModel() && !m_levels->activeIsWorksheet()) {
        levelName = m_levels->activeName();
        levelZ = m_levels->activeElevation();
        haveLevel = true;
    } else {
        for (const QJsonValue& v : storeys) {
            const QJsonObject s = v.toObject();
            if (!s.value("model").toBool() && !s.value("worksheet").toBool()) {
                levelName = s.value("name").toString();
                levelZ = s.value("elevation").toDouble();
                haveLevel = true;
                break;
            }
        }
    }
    if (!haveLevel) {
        showError(tr("Sketch"), tr("A sketch needs a building level."));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("New sketch"));
    auto* form = new QFormLayout(&dialog);
    auto* name = new QLineEdit(tr("Sketch"), &dialog);
    name->setObjectName(QStringLiteral("sketchName"));
    auto* plane = new QComboBox(&dialog);
    plane->setObjectName(QStringLiteral("sketchPlane"));
    plane->addItem(tr("At level %1").arg(levelName), QStringLiteral("level"));
    plane->addItem(tr("On a face"), QStringLiteral("face"));
    for (const QJsonValue& v : bridge("work_planes").value("work_planes").toArray()) {
        const QJsonObject p = v.toObject();
        plane->addItem(tr("On work plane \"%1\"").arg(p.value("name").toString()),
                       QStringLiteral("named:") + p.value("id").toString());
    }
    form->addRow(tr("Name:"), name);
    form->addRow(tr("Plane:"), plane);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QString text = name->text().trimmed();
    if (text.isEmpty()) {
        showError(tr("Sketch"), tr("A sketch needs a name."));
        return;
    }
    const QString chosen = plane->currentData().toString();
    if (chosen.startsWith(QLatin1String("named:"))) {
        createSketchAt(levelZ, text, QStringLiteral("named"), {}, {}, QString(), chosen.mid(6));
        return;
    }
    if (chosen == QLatin1String("face")) {
        setTool(Tool::None);
        m_pendingSketchName = text;
        m_sketchFacePick = true;
        m_viewport->setFacePickMode(true);
        m_viewport->setFocus();
        m_status->showMessage(tr("Click a face; the sketch opens on its plane"));
        return;
    }
    createSketchAt(levelZ, text, QStringLiteral("level"));
}

void MainWindow::workPlanesCommand()
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Work planes"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* list = new QListWidget(&dialog);
    list->setObjectName(QStringLiteral("workPlaneList"));
    layout->addWidget(list);
    auto* save = new QPushButton(tr("Save from a face..."), &dialog);
    save->setObjectName(QStringLiteral("workPlaneSave"));
    auto* grid = new QPushButton(tr("From a grid..."), &dialog);
    grid->setObjectName(QStringLiteral("workPlaneGrid"));
    auto* remove = new QPushButton(tr("Delete"), &dialog);
    remove->setObjectName(QStringLiteral("workPlaneDelete"));
    auto* row = new QHBoxLayout;
    row->addWidget(save);
    row->addWidget(grid);
    row->addWidget(remove);
    row->addStretch(1);
    layout->addLayout(row);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    layout->addWidget(buttons);
    auto refresh = [this, list] {
        list->clear();
        for (const QJsonValue& v : bridge("work_planes").value("work_planes").toArray()) {
            const QJsonObject p = v.toObject();
            const QJsonArray o = p.value("origin").toArray();
            auto* item = new QListWidgetItem(tr("%1  (%2, %3, %4)").arg(p.value("name").toString())
                .arg(o.at(0).toDouble(), 0, 'f', 2).arg(o.at(1).toDouble(), 0, 'f', 2)
                .arg(o.at(2).toDouble(), 0, 'f', 2), list);
            item->setData(Qt::UserRole, p.value("id").toString());
        }
    };
    refresh();
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(save, &QPushButton::clicked, &dialog, [this, &dialog] {
        bool ok = false;
        const QString name = QInputDialog::getText(&dialog, tr("Save work plane"), tr("Name:"),
            QLineEdit::Normal, tr("Work plane"), &ok).trimmed();
        if (!ok || name.isEmpty())
            return;
        m_pendingWorkPlaneName = name;
        m_workPlaneFacePick = true;
        dialog.accept();
        setTool(Tool::None);
        m_viewport->setFacePickMode(true);
        m_viewport->setFocus();
        m_status->showMessage(tr("Click a face to save its plane as \"%1\"").arg(name));
    });
    connect(grid, &QPushButton::clicked, &dialog, [this, &dialog, refresh] {
        const QJsonObject data = bridge("grid_axes", {m_levels->activeStorey()});
        if (!data.value("ok").toBool()) {
            showError(tr("Work plane"), data.value("error").toString());
            return;
        }
        QStringList tags;
        for (const QJsonValue& v : data.value("axes").toArray())
            tags << v.toObject().value("tag").toString();
        if (tags.isEmpty()) {
            m_status->showMessage(tr("The active level has no grid"));
            return;
        }
        bool ok = false;
        const QString tag = QInputDialog::getItem(&dialog, tr("Work plane from a grid"),
            tr("Grid axis:"), tags, 0, false, &ok);
        if (!ok || tag.isEmpty())
            return;
        const QString name = QInputDialog::getText(&dialog, tr("Work plane from a grid"), tr("Name:"),
            QLineEdit::Normal, tr("Grid %1").arg(tag), &ok).trimmed();
        if (!ok || name.isEmpty())
            return;
        const QJsonObject r = bridge("grid_work_plane", {m_levels->activeStorey(), tag, name});
        if (!r.value("ok").toBool()) {
            showError(tr("Work plane"), r.value("error").toString());
            return;
        }
        m_settings = r.value("settings").toObject();
        setWindowModified(isDirty());
        refresh();
        m_status->showMessage(tr("Work plane \"%1\" saved").arg(name));
    });
    connect(remove, &QPushButton::clicked, &dialog, [this, list, refresh] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("delete_work_plane", {item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool())
            showError(tr("Work plane"), r.value("error").toString());
        else
            refresh();
    });
    dialog.exec();
}

bool MainWindow::createSketchAt(double z, const QString& name, const QString& source, const QJsonArray& normal,
                                const QJsonArray& origin, const QString& host, const QString& planeId)
{
    const QJsonObject r = bridge("create_sketch",
        {name, QString::number(z, 'g', 17), source,
         normal.isEmpty() ? QString() : QString::fromUtf8(QJsonDocument(normal).toJson(QJsonDocument::Compact)),
         origin.isEmpty() ? QString() : QString::fromUtf8(QJsonDocument(origin).toJson(QJsonDocument::Compact)),
         host, QString(), QString(), planeId, QString()});
    if (!r.value("ok").toBool()) {
        showError(tr("Sketch"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    openPlanTab(r.value("guid").toString());
    m_status->showMessage(tr("Draw freely with lines, arcs and rectangles; then Model > Convert sketch..."));
    return true;
}

void MainWindow::createAssemblyCommand()
{
    // W4.1: group the selection into an IfcElementAssembly.
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select elements of one level to group into an assembly"));
        return;
    }
    bool ok = false;
    const QString name = QInputDialog::getText(this, tr("Create assembly"), tr("Name:"),
        QLineEdit::Normal, tr("Assembly"), &ok).trimmed();
    if (!ok || name.isEmpty())
        return;
    const QJsonObject r = bridge("create_assembly", {name, jsonList(m_selection)});
    if (!r.value("ok").toBool()) {
        showError(tr("Create assembly"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("Assembly \"%1\" created").arg(name));
}

void MainWindow::assembliesCommand()
{
    const QJsonObject data = bridge("assemblies");
    if (!data.value("ok").toBool()) {
        showError(tr("Assemblies"), data.value("error").toString());
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Assemblies"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* list = new QListWidget(&dialog);
    list->setObjectName(QStringLiteral("assemblyList"));
    for (const QJsonValue& v : data.value("assemblies").toArray()) {
        const QJsonObject a = v.toObject();
        auto* item = new QListWidgetItem(tr("%1  (%2 elements, %3 m³)")
            .arg(a.value("name").toString())
            .arg(a.value("count").toInt())
            .arg(QString::number(a.value("volume").toDouble(), 'f', 2)), list);
        item->setData(Qt::UserRole, a.value("guid").toString());
    }
    layout->addWidget(list);
    auto* views = new QPushButton(tr("Create views"), &dialog);
    views->setObjectName(QStringLiteral("assemblyViews"));
    layout->addWidget(views);
    auto* sheet = new QPushButton(tr("Sheet..."), &dialog);
    sheet->setObjectName(QStringLiteral("assemblySheet"));
    sheet->setToolTip(tr("Create a sheet with the assembly's plan, section and 3D views"));
    layout->addWidget(sheet);
    auto* remove = new QPushButton(tr("Delete (keep members)"), &dialog);
    remove->setObjectName(QStringLiteral("assemblyDelete"));
    layout->addWidget(remove);
    connect(views, &QPushButton::clicked, &dialog, [this, list] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("create_assembly_views", {item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Assemblies"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Assembly views created: %n view(s)", nullptr, r.value("count").toInt()));
    });
    connect(sheet, &QPushButton::clicked, &dialog, [this, list] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("create_assembly_sheet",
            {item->data(Qt::UserRole).toString(), QStringLiteral("A2")});
        if (!r.value("ok").toBool()) {
            showError(tr("Assemblies"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        openSheet(r.value("sheet").toString());
        m_status->showMessage(tr("Assembly sheet %1 created").arg(r.value("sheet").toString()));
    });
    auto* bom = new QPushButton(tr("BOM..."), &dialog);
    bom->setObjectName(QStringLiteral("assemblyBom"));
    layout->addWidget(bom);
    auto* markParts = new QPushButton(tr("Mark parts..."), &dialog);
    markParts->setObjectName(QStringLiteral("assemblyMarkParts"));
    layout->addWidget(markParts);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    layout->addWidget(buttons);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(bom, &QPushButton::clicked, &dialog, [this, list] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("assembly_bom", {item->data(Qt::UserRole).toString()});
        if (!r.value("ok").toBool()) {
            showError(tr("Assembly BOM"), r.value("error").toString());
            return;
        }
        QDialog sheet(this);
        sheet.setWindowTitle(tr("Assembly BOM"));
        auto* box = new QVBoxLayout(&sheet);
        auto* table = new QTableWidget(&sheet);
        const QJsonArray rows = r.value("rows").toArray();
        table->setColumnCount(4);
        table->setHorizontalHeaderLabels({tr("Type"), tr("Count"), tr("Unit"), tr("Quantity")});
        table->setRowCount(rows.size());
        for (int i = 0; i < rows.size(); ++i) {
            const QJsonObject row = rows.at(i).toObject();
            table->setItem(i, 0, new QTableWidgetItem(row.value("type").toString()));
            table->setItem(i, 1, new QTableWidgetItem(QString::number(row.value("count").toInt())));
            table->setItem(i, 2, new QTableWidgetItem(row.value("unit").toString()));
            table->setItem(i, 3, new QTableWidgetItem(QString::number(row.value("quantity").toDouble(), 'f', 2)));
        }
        box->addWidget(table);
        const QJsonObject totals = r.value("totals").toObject();
        QStringList summary;
        for (auto it = totals.begin(); it != totals.end(); ++it)
            summary << QStringLiteral("%1 %2").arg(QString::number(it.value().toDouble(), 'f', 2), it.key());
        box->addWidget(new QLabel(tr("Total: %1").arg(summary.join(QStringLiteral(", "))), &sheet));
        auto* close = new QDialogButtonBox(QDialogButtonBox::Close, &sheet);
        box->addWidget(close);
        connect(close, &QDialogButtonBox::rejected, &sheet, &QDialog::reject);
        sheet.exec();
    });
    connect(markParts, &QPushButton::clicked, &dialog, [this, list] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        bool ok = false;
        const QString prefix = QInputDialog::getText(this, tr("Mark parts"), tr("Prefix:"),
            QLineEdit::Normal, QStringLiteral("P"), &ok).trimmed();
        if (!ok)
            return;
        const QJsonObject r = bridge("mark_parts", {item->data(Qt::UserRole).toString(), prefix});
        if (!r.value("ok").toBool()) {
            showError(tr("Mark parts"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        m_status->showMessage(tr("Parts marked: %n", nullptr, r.value("count").toInt()));
    });
    connect(remove, &QPushButton::clicked, &dialog, [this, list] {
        QListWidgetItem* item = list->currentItem();
        if (item == nullptr)
            return;
        const QJsonObject r = bridge("delete_assembly",
            {item->data(Qt::UserRole).toString(), QStringLiteral("true")});
        if (!r.value("ok").toBool()) {
            showError(tr("Assemblies"), r.value("error").toString());
            return;
        }
        afterEdit(r);
        delete list->takeItem(list->row(item));
    });
    dialog.exec();
}

void MainWindow::dividePartsCommand()
{
    // W4.3: split walls by length, slabs and roofs into strips.
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select walls, slabs or roofs to divide"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Divide parts"));
    auto* form = new QFormLayout(&dialog);
    auto* count = new QSpinBox(&dialog);
    count->setObjectName(QStringLiteral("partsCount"));
    count->setRange(2, 50);
    count->setValue(2);
    auto* axis = new QComboBox(&dialog);
    axis->setObjectName(QStringLiteral("partsAxis"));
    axis->addItem(tr("Across X"), QStringLiteral("x"));
    axis->addItem(tr("Across Y"), QStringLiteral("y"));
    form->addRow(tr("Parts:"), count);
    form->addRow(tr("Slab strips:"), axis);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("divide_parts",
        {jsonList(m_selection), QString::number(count->value()), axis->currentData().toString()});
    if (!r.value("ok").toBool()) {
        showError(tr("Divide parts"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    QStringList created;
    for (const QJsonValue& v : r.value("created").toArray())
        created << v.toString();
    if (!created.isEmpty())
        setSelection(created);
    m_status->showMessage(tr("Divided: %n part(s)", nullptr, int(created.size())));
}

void MainWindow::togglePartsCommand()
{
    // W4.4: show the parts or the original body of divided elements.
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select a divided element first"));
        return;
    }
    const QJsonArray items = bridge("parts").value("parts").toArray();
    int toggled = 0;
    for (const QString& guid : m_selection) {
        bool show = true;
        bool found = false;
        for (const QJsonValue& v : items) {
            const QJsonObject p = v.toObject();
            if (p.value("guid").toString() == guid) {
                show = !p.value("show_parts").toBool(true);
                found = true;
                break;
            }
        }
        if (!found)
            continue;
        const QJsonObject r = bridge("set_parts_visible",
            {guid, show ? QStringLiteral("true") : QStringLiteral("false")});
        if (r.value("ok").toBool()) {
            afterEdit(r);
            ++toggled;
        }
    }
    m_status->showMessage(tr("Toggled: %n element(s)", nullptr, toggled));
}

void MainWindow::mergePartsCommand()
{
    // W4.3: remove the parts and restore the element's own body.
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select a divided wall, slab or roof"));
        return;
    }
    int merged = 0;
    QString error;
    for (const QString& guid : m_selection) {
        const QJsonObject r = bridge("merge_parts", {guid});
        if (!r.value("ok").toBool()) {
            error = r.value("error").toString();
            continue;
        }
        afterEdit(r);
        ++merged;
    }
    if (!error.isEmpty())
        showError(tr("Merge parts"), error);
    m_status->showMessage(tr("Merged: %n element(s)", nullptr, merged));
}

void MainWindow::convertSketchCommand()
{
    const QString sketch = m_levels->activeStorey();
    if (!m_levels->activeIsWorksheet()) {
        showError(tr("Convert sketch"), tr("Open a sketch worksheet first."));
        return;
    }
    QJsonObject info;
    for (const QJsonValue& v : bridge("sketches").value("sketches").toArray())
        if (v.toObject().value("guid").toString() == sketch)
            info = v.toObject();
    if (info.isEmpty()) {
        showError(tr("Convert sketch"), tr("This worksheet is not a sketch. Use Model > New sketch... first."));
        return;
    }
    const QJsonArray origin = info.value("plane").toObject().value("origin").toArray();
    const double z = origin.size() > 2 ? origin.at(2).toDouble() : 0.0;
    QJsonArray storeys = bridge("storeys").value("storeys").toArray();
    QHash<QString, double> elevations;
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Convert sketch"));
    auto* form = new QFormLayout(&dialog);
    auto* target = new QComboBox(&dialog);
    target->setObjectName(QStringLiteral("sketchTargetLevel"));
    for (const QJsonValue& v : storeys) {
        const QJsonObject s = v.toObject();
        if (s.value("model").toBool() || s.value("worksheet").toBool())
            continue;
        target->addItem(s.value("name").toString(), s.value("guid").toString());
        elevations.insert(s.value("guid").toString(), s.value("elevation").toDouble());
    }
    if (target->count() == 0) {
        showError(tr("Convert sketch"), tr("A conversion needs a building level."));
        return;
    }
    auto* mode = new QComboBox(&dialog);
    mode->setObjectName(QStringLiteral("sketchConvertMode"));
    mode->addItem(tr("Walls from lines"), QStringLiteral("walls"));
    mode->addItem(tr("Slab from closed loops"), QStringLiteral("slab"));
    mode->addItem(tr("Flat roof from closed loops"), QStringLiteral("roof"));
    mode->addItem(tr("Opening from closed loops"), QStringLiteral("opening"));
    mode->addItem(tr("Ceiling from closed loops"), QStringLiteral("ceiling"));
    const QJsonArray planeNormal = info.value("plane").toObject().value("normal").toArray();
    if (planeNormal.size() == 3 && std::abs(planeNormal.at(2).toDouble()) < 0.99) {
        const int opening = mode->findData(QStringLiteral("opening"));
        mode->setCurrentIndex(!info.value("host").toString().isEmpty() && opening >= 0 ? opening : 1);
    }
    auto* height = new QDoubleSpinBox(&dialog);
    height->setObjectName(QStringLiteral("sketchWallHeight"));
    height->setRange(0.1, 20.0);
    height->setDecimals(2);
    height->setValue(3.0);
    height->setSuffix(tr(" m"));
    auto* offsetLabel = new QLabel(&dialog);
    offsetLabel->setObjectName(QStringLiteral("sketchOffset"));
    form->addRow(tr("Sketch:"), new QLabel(info.value("name").toString(), &dialog));
    form->addRow(tr("Create:"), mode);
    form->addRow(tr("Target level:"), target);
    form->addRow(tr("Wall height:"), height);
    form->addRow(offsetLabel);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    auto updateOffset = [=] {
        const double offset = z - elevations.value(target->currentData().toString(), 0.0);
        offsetLabel->setText(tr("Sketch plane %1 m; offset above the level %2 m")
                                 .arg(QString::number(z, 'f', 2), QString::number(offset, 'f', 2)));
    };
    connect(target, &QComboBox::currentIndexChanged, this, [updateOffset] { updateOffset(); });
    updateOffset();
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("convert_sketch",
        {sketch, target->currentData().toString(), mode->currentData().toString(),
         QString::number(height->value(), 'g', 17)});
    if (!r.value("ok").toBool()) {
        showError(tr("Convert sketch"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    QStringList created;
    for (const QJsonValue& v : r.value("created").toArray())
        created << v.toString();
    if (!created.isEmpty())
        setSelection(created);
    m_status->showMessage(tr("Sketch converted: %n element(s)", nullptr, int(created.size())));
}

void MainWindow::updateSketchCommand()
{
    // W16: re-run the last conversion after the sketch's lines changed.
    const QString sketch = m_levels->activeStorey();
    if (!m_levels->activeIsWorksheet()) {
        showError(tr("Update sketch"), tr("Open a sketch worksheet first."));
        return;
    }
    const QJsonObject r = bridge("update_sketch", {sketch});
    if (!r.value("ok").toBool()) {
        showError(tr("Update sketch"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    QStringList created;
    for (const QJsonValue& v : r.value("created").toArray())
        created << v.toString();
    if (!created.isEmpty())
        setSelection(created);
    m_status->showMessage(tr("Sketch updated: %n element(s)", nullptr, int(created.size())));
}

void MainWindow::convert2DCommand()
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select 2D lines or closed shapes first"));
        return;
    }
    QJsonArray storeys = bridge("storeys").value("storeys").toArray();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Convert selected 2D"));
    auto* form = new QFormLayout(&dialog);
    auto* target = new QComboBox(&dialog);
    target->setObjectName(QStringLiteral("convert2DTargetLevel"));
    for (const QJsonValue& v : storeys) {
        const QJsonObject s = v.toObject();
        if (s.value("model").toBool() || s.value("worksheet").toBool())
            continue;
        target->addItem(s.value("name").toString(), s.value("guid").toString());
    }
    if (target->count() == 0) {
        showError(tr("Convert selected 2D"), tr("A conversion needs a building level."));
        return;
    }
    auto* mode = new QComboBox(&dialog);
    mode->setObjectName(QStringLiteral("convert2DMode"));
    mode->addItem(tr("Walls from lines"), QStringLiteral("walls"));
    mode->addItem(tr("Slab from closed loops"), QStringLiteral("slab"));
    mode->addItem(tr("Flat roof from closed loops"), QStringLiteral("roof"));
    mode->addItem(tr("Ceiling from closed loops"), QStringLiteral("ceiling"));
    auto* height = new QDoubleSpinBox(&dialog);
    height->setObjectName(QStringLiteral("convert2DWallHeight"));
    height->setRange(0.1, 20.0);
    height->setDecimals(2);
    height->setValue(3.0);
    height->setSuffix(tr(" m"));
    form->addRow(tr("Create:"), mode);
    form->addRow(tr("Target level:"), target);
    form->addRow(tr("Wall height:"), height);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("convert_shapes",
        {jsonList(m_selection), target->currentData().toString(), mode->currentData().toString(),
         QString::number(height->value(), 'g', 17)});
    if (!r.value("ok").toBool()) {
        showError(tr("Convert selected 2D"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    QStringList created;
    for (const QJsonValue& v : r.value("created").toArray())
        created << v.toString();
    if (!created.isEmpty())
        setSelection(created);
    m_status->showMessage(tr("Converted: %n element(s)", nullptr, int(created.size())));
}

void MainWindow::pickLinesCommand()
{
    // W16: Pick Lines — trace selected model elements onto the active sketch.
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select walls, slabs or other elements to trace first"));
        return;
    }
    if (!m_levels->activeIsWorksheet()) {
        showError(tr("Pick lines"), tr("Open a sketch worksheet first."));
        return;
    }
    const QJsonObject r = bridge("pick_lines", {m_levels->activeStorey(), jsonList(m_selection)});
    if (!r.value("ok").toBool()) {
        showError(tr("Pick lines"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n line(s) traced onto the sketch", nullptr, r.value("count").toInt()));
}

bool MainWindow::worksheetCommand(const char* command, const QStringList& args){
    const QJsonObject r = bridge(command, args);
    if (!r.value("ok").toBool()) {
        showError(tr("Worksheet"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    refreshSheets(true);
    return true;
}

bool MainWindow::createWorksheet(const QString& name)
{
    // D98: Archicad's independent worksheet: a 2D space opened in its own tab, every 2D tool works there.
    const QJsonObject r = bridge("create_worksheet", {name});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not create the worksheet"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    openPlanTab(r.value("guid").toString());
    m_status->showMessage(tr("Draw on the worksheet; place pictures with File > Place underlay; put it on a sheet from Drawings"));
    return true;
}

bool MainWindow::createModel(const QString& name)
{
    const QJsonObject r = bridge("create_model", {name});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not create the model"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_levels->setActive(r.value("guid").toString());
    m_status->showMessage(tr("Draw the model here, then place it on levels with Place model (U)"));
    return true;
}

bool MainWindow::placeModelAt(QPointF p, bool turned)
{
    if (m_levels->activeIsModel()) {
        m_status->showMessage(tr("Choose a building level to place the model on"));
        return false;
    }
    QJsonObject model = m_tool == Tool::PlaceModel ? currentType() : QJsonObject();
    if (model.isEmpty())
        model = bridge("models").value("models").toArray().first().toObject();
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("place_model", {model.value("guid").toString(), m_levels->activeStorey(), num(p.x()),
        num(p.y()), num(turned ? M_PI / 2 : 0.0)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not place it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::updateModelInstances()
{
    const QJsonArray models = bridge("models").value("models").toArray();
    QString guid;
    if (m_levels->activeIsModel())
        guid = m_levels->activeStorey();
    else if (models.size() == 1)
        guid = models.first().toObject().value("guid").toString();
    else if (!models.isEmpty()) {
        QStringList names;
        for (const auto& m : models)
            names << m.toObject().value("name").toString();
        bool ok = false;
        const QString choice = QInputDialog::getItem(this, tr("Update model instances"), tr("Model:"), names, 0, false, &ok);
        if (!ok)
            return false;
        guid = models.at(names.indexOf(choice)).toObject().value("guid").toString();
    }
    if (guid.isEmpty()) {
        m_status->showMessage(tr("There are no models yet"));
        return false;
    }
    const QJsonObject r = bridge("update_model_instances", {guid});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not update: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n instance(s) updated", nullptr, r.value("count").toInt()));
    return true;
}

bool MainWindow::explodeSelectedInstance()
{
    QString instance;
    for (const QString& g : std::as_const(m_selection))
        if (m_instanceOf.contains(g))
            instance = m_instanceOf.value(g);
    if (instance.isEmpty()) {
        m_status->showMessage(tr("Select a placed model first"));
        return false;
    }
    const QJsonObject r = bridge("explode_instance", {instance});
    if (!r.value("ok").toBool())
        return false;
    afterEdit(r);
    return true;
}

bool MainWindow::createLayer(const QString& name)
{
    const QJsonObject r = bridge("create_layer", {name});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not create the layer: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::assignSelectionToLayer(const QString& layer)
{
    const QJsonObject r = bridge("assign_layer", {jsonList(m_selection), layer});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not change the layer: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n element(s) moved to %1", nullptr, int(m_selection.size())).arg(layer));
    return true;
}

void MainWindow::setLayerVisible(const QString& layer, bool visible)
{
    if (visible)
        m_hiddenLayers.remove(layer);
    else
        m_hiddenLayers.insert(layer);
    saveLayerStates();
    refreshLayers();
}

void MainWindow::setLayerLocked(const QString& layer, bool locked)
{
    if (locked)
        m_lockedLayers.insert(layer);
    else
        m_lockedLayers.remove(layer);
    saveLayerStates();
    refreshLayers();
}

bool MainWindow::setActiveLayer(const QString& layer)
{
    const QJsonObject r = bridge("set_active_layer", {layer});
    refreshLayers();
    if (r.value("ok").toBool())
        m_status->showMessage(tr("New elements go on layer %1").arg(layer));
    return r.value("ok").toBool();
}

bool MainWindow::saveView(const QString& name)
{
    QJsonArray planes;
    for (const CutPlane& p : std::as_const(m_cuts[modelView()].planes))
        planes.append(cutPlaneToJson(p));
    QJsonObject data{{"hidden", QJsonArray::fromStringList(QStringList(m_hiddenLayers.begin(), m_hiddenLayers.end()))},
        {"locked", QJsonArray::fromStringList(QStringList(m_lockedLayers.begin(), m_lockedLayers.end()))},
        {"level", m_levels->activeStorey()}, {"plan", m_viewport->isPlanView()},
        {"cut", m_planCut->isChecked() ? QJsonValue(m_cutHeight->value()) : QJsonValue()},
        {"planes", planes},
        {"linesOnly", m_viewport->linesOnly()}, {"whiteModel", m_viewport->whiteModel()},
        {"shadows", m_viewport->shadows()}, {"purpose", m_viewport->graphics().purpose()}};
    const QJsonObject r = bridge("save_view", {name, QString::fromUtf8(QJsonDocument(data).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not save the view: %1").arg(r.value("error").toString()));
        return false;
    }
    m_currentView = name;
    afterEdit(r);
    return true;
}

bool MainWindow::applyView(const QString& name)
{
    for (const auto& v : bridge("views").value("views").toArray()) {
        const QJsonObject o = v.toObject();
        if (o.value("name").toString() != name)
            continue;
        const QJsonObject data = o.value("data").toObject();
        if (!data.value("purpose").toString().isEmpty()) // D73; the view's own layer states win below
            bridge("set_purpose", {data.value("purpose").toString()});
        m_settings = bridge("project_settings").value("settings").toObject();
        m_hiddenLayers.clear();
        m_lockedLayers.clear();
        for (const auto& l : data.value("hidden").toArray())
            m_hiddenLayers.insert(l.toString());
        for (const auto& l : data.value("locked").toArray())
            m_lockedLayers.insert(l.toString());
        if (!data.value("level").toString().isEmpty())
            m_levels->setActive(data.value("level").toString());
        if (data.contains("linesOnly"))
            findChild<QAction*>(QStringLiteral("actionLinesOnly"))->setChecked(data.value("linesOnly").toBool());
        if (data.contains("whiteModel"))
            findChild<QAction*>(QStringLiteral("actionWhiteModel"))->setChecked(data.value("whiteModel").toBool());
        if (data.contains("sketch"))
            findChild<QAction*>(QStringLiteral("actionSketchStyle"))->setChecked(data.value("sketch").toBool());
        if (data.contains("xray"))
            findChild<QAction*>(QStringLiteral("actionXray"))->setChecked(data.value("xray").toBool());
        if (data.contains("shadows"))
            findChild<QAction*>(QStringLiteral("actionShadows"))->setChecked(data.value("shadows").toBool());
        if (data.value("cut").isDouble()) {
            m_cutHeight->setValue(data.value("cut").toDouble());
            m_planCut->setChecked(true);
        } else if (data.contains("cut")) {
            m_planCut->setChecked(false);
        }
        { // D95: the 3D view's user cut planes travel with the view
            CutSettings& three = m_cuts[modelView()];
            three.planes.clear();
            for (const auto& v : data.value("planes").toArray()) {
                bool ok = false;
                const CutPlane p = cutPlaneFromJson(v.toObject(), &ok);
                if (ok)
                    three.planes.append(p);
            }
            three.selectedPlane = -1;
            const bool hasBox = std::any_of(three.planes.cbegin(), three.planes.cend(), isSectionBoxPlane);
            {
                const QSignalBlocker block(m_sectionBox);
                m_sectionBox->setChecked(hasBox);
            }
            if (data.value("cut").isDouble()) {
                three.planCut = true;
                three.height = data.value("cut").toDouble();
            } else if (data.contains("cut")) {
                three.planCut = false;
            }
            if (m_viewport != modelView())
                applyCutsTo(modelView(), three);
        }
        if (data.contains("plan"))
            setPlanView(data.value("plan").toBool());
        applyCuts();
        pushCutPlanesToPanel();
        m_currentView = name;
        saveLayerStates();
        refreshLayers();
        refreshAnnotations();
        regenerateOpenDrawings();
        m_status->showMessage(tr("View %1").arg(name));
        return true;
    }
    return false;
}

int MainWindow::gridLineCount() const
{
    return m_viewport->gridLineCount();
}

static QJsonObject firstType(const QJsonObject& listing)
{
    const QJsonArray types = listing.value("types").toArray();
    return types.isEmpty() ? QJsonObject() : types.first().toObject();
}

bool MainWindow::columnAt(QPointF p, bool turned)
{
    const Snap s = m_twoPointTool->snapper().snap(p, m_twoPointTool->tolerance());
    QJsonObject type = m_tool == Tool::Column ? currentType() : QJsonObject();
    if (type.isEmpty())
        type = firstType(bridge("column_types"));
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("create_column", {m_levels->activeStorey(), type.value("guid").toString(), num(s.point.x()),
        num(s.point.y()), num(m_wallHeight->value()), num(turned ? M_PI / 2 : 0.0),
        num(m_memberLeanX->value()), num(m_memberLeanY->value()),
        QString::number(m_memberTaper->value(), 'g', 17), QString::number(m_memberSegments->value())});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not place it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::createSegment(QPointF p1, QPointF p2)
{
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    QJsonObject r;
    if (m_tool == Tool::CurtainWall) {
        r = bridge("create_curtain_wall", {m_levels->activeStorey(), num(p1.x()), num(p1.y()), num(p2.x()),
            num(p2.y()), num(m_wallHeight->value()), QStringLiteral("1.5"), QStringLiteral("0.04")});
    } else if (m_tool == Tool::Grid) {
        r = bridge("add_grid_axis", {m_levels->activeStorey(), num(p1.x()), num(p1.y()), num(p2.x()), num(p2.y()), QString()});
    } else {
        QJsonObject type = m_tool == Tool::Beam ? currentType() : QJsonObject();
        if (type.isEmpty())
            type = firstType(bridge("beam_types"));
        const double memberTop = m_levels->activeElevation() + m_wallHeight->value();
        r = bridge("create_beam", {m_levels->activeStorey(), type.value("guid").toString(), num(p1.x()), num(p1.y()),
            num(p2.x()), num(p2.y()), num(memberTop), num(memberTop + m_memberTop2->value()),
            QString::number(m_memberTaper->value(), 'g', 17), QString::number(m_memberSegments->value())});
    }
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not create it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::createDetail(const QVector<QPointF>& outline)
{
    QJsonArray points;
    for (const QPointF& p : outline)
        points.append(QJsonArray{p.x(), p.y()});
    const QJsonObject r = bridge("create_detail", {m_levels->activeStorey(),
        QString::fromUtf8(QJsonDocument(points).toJson(QJsonDocument::Compact)),
        QString::number(m_detailScale ? m_detailScale->value() : 20), QString()});
    if (!r.value("ok").toBool()) {
        showError(tr("Detail"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("Detail created: %1").arg(r.value("name").toString()));
    return true;
}

bool MainWindow::createSlab(const QVector<QPointF>& outline)
{
    QJsonArray pts;
    for (const QPointF& p : outline)
        pts.append(QJsonArray{p.x(), p.y()});
    QJsonObject type = m_tool == Tool::Slab ? currentType() : QJsonObject();
    if (type.isEmpty()) {
        const QJsonArray types = bridge("slab_types").value("types").toArray();
        if (types.isEmpty())
            return false;
        type = types.first().toObject();
    }
    const QJsonObject r = bridge("create_slab", {m_levels->activeStorey(), type.value("guid").toString(),
        QString::fromUtf8(QJsonDocument(pts).toJson(QJsonDocument::Compact)), QStringLiteral("0")});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not create the slab: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    const QString guid = r.value("guid").toString();
    const double sx = m_slabSlopeX ? m_slabSlopeX->value() : 0.0;
    const double sy = m_slabSlopeY ? m_slabSlopeY->value() : 0.0;
    if (!guid.isEmpty() && (sx != 0.0 || sy != 0.0)) { // D168: the tool strip's slope
        const QJsonObject slope = bridge("set_slab_slope", {jsonList({guid}),
            QString::number(sx, 'g', 17), QString::number(sy, 'g', 17)});
        if (slope.value("ok").toBool())
            afterEdit(slope);
    }
    if (!guid.isEmpty() && m_slabEdge && m_slabEdge->isChecked()) { // D168: the edge member
        const QJsonObject edge = bridge("add_slab_edge", {guid, QStringLiteral("0.02"), QStringLiteral("0.2")});
        if (edge.value("ok").toBool())
            afterEdit(edge);
    }
    return true;
}

bool MainWindow::slabFromWalls(const QStringList& walls)
{
    const QJsonObject outline = bridge("slab_outline_from_walls", {jsonList(walls)});
    if (!outline.value("ok").toBool()) {
        showError(tr("Cannot make a slab from these walls"), outline.value("error").toString());
        return false;
    }
    QVector<QPointF> pts;
    for (const auto& p : outline.value("points").toArray())
        pts << QPointF(p.toArray().at(0).toDouble(), p.toArray().at(1).toDouble());
    return createSlab(pts);
}

bool MainWindow::insertOpening(const Host& host)
{
    const QString kind = m_tool == Tool::Window ? QStringLiteral("window") : QStringLiteral("door");
    QJsonObject type = currentType();
    if (type.isEmpty()) {
        const QJsonArray types = bridge("opening_types", {kind}).value("types").toArray();
        if (types.isEmpty())
            return false;
        type = types.first().toObject();
    }
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    const QJsonObject r = bridge("insert_opening", {kind, host.wallGuid, type.value("guid").toString(), num(host.along),
        num(type.value("width").toDouble()), num(type.value("height").toDouble()), num(type.value("sill").toDouble())});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not place it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    refreshSnapData();
    return true;
}

bool MainWindow::createWall(const WallSegment& s)
{
    QJsonObject type = m_tool == Tool::Wall ? currentType() : QJsonObject();
    if (type.isEmpty()) {
        const QJsonArray types = bridge("wall_types").value("types").toArray();
        if (types.isEmpty())
            return false;
        type = types.first().toObject();
    }
    auto num = [](double v) { return QString::number(v, 'g', 17); };
    StepTimer createTimer(m_timings, "bridgeCreateWall");
    const QJsonObject r = s.through // D97: a curved wall
        ? bridge("create_curved_wall", {m_levels->activeStorey(), type.value("guid").toString(), num(s.p1.x()),
              num(s.p1.y()), num(s.through->x()), num(s.through->y()), num(s.p2.x()), num(s.p2.y()),
              num(m_wallHeight->value()), wallReference()})
        : bridge("create_wall", {m_levels->activeStorey(), type.value("guid").toString(),
              num(s.p1.x()), num(s.p1.y()), num(s.p2.x()), num(s.p2.y()), num(m_wallHeight->value()), s.joinStart,
              s.joinEnd, wallReference()});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not create the wall: %1").arg(r.value("error").toString()));
        return false;
    }
    m_wallTool->setLastWall(r.value("guid").toString());
    afterEdit(r);
    refreshSnapData();
    return true;
}

QString MainWindow::wallReference() const
{
    // The Wall tool's choice (D97); empty (the centre) when the tool strip was never built.
    return m_wallReference ? m_wallReference->currentData().toString() : QString();
}

bool MainWindow::saveWallProfile(const QString& shapeGuid, const QString& name)
{
    const QJsonObject r = bridge("save_wall_profile", {shapeGuid, name});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    loadProjectSettings();
    setWindowModified(isDirty());
    refreshProperties();
    m_status->showMessage(tr("Wall profile %1 saved: choose it in a wall's Properties > Geometry > Profile").arg(name));
    return true;
}


QJsonObject MainWindow::captureToolSettings() const
{
    QJsonObject fields;
    for (QWidget* w : m_toolOptions->findChildren<QWidget*>()) {
        const QString name = w->objectName();
        if (name.isEmpty() || name == QLatin1String("favouritesButton") || name == QLatin1String("objectVersionCombo")
            || !w->isVisibleTo(m_toolOptions))
            continue; // (the object's version goes with the object, below)
        if (auto* combo = qobject_cast<QComboBox*>(w)) {
            // types by name (their ids are the project's); other choices by their key, else their text
            const QVariant data = combo->currentData();
            fields.insert(name, combo == m_types || !data.isValid() || data.typeId() == QMetaType::QJsonObject
                    ? combo->currentText() : data.toString());
        } else if (auto* spin = qobject_cast<QDoubleSpinBox*>(w)) {
            fields.insert(name, spin->value());
        } else if (auto* ispin = qobject_cast<QSpinBox*>(w)) {
            fields.insert(name, ispin->value());
        } else if (auto* check = qobject_cast<QCheckBox*>(w)) {
            fields.insert(name, check->isChecked());
        }
    }
    QJsonObject out{{"tool", favouriteTool(m_tool)}, {"fields", fields}};
    if (m_tool == Tool::Object && m_library && !m_library->currentObject().isEmpty()) // D100: its version, or Custom
        out.insert("object", QJsonObject{{"id", m_library->currentObject()}, {"version", currentObjectVersion()},
            {"params", m_objectCustom ? m_objectValues : QJsonObject()}});
    return out;
}

bool MainWindow::applyToolSettings(const QJsonObject& favourite)
{
    const QString key = favourite.value("tool").toString();
    Tool tool = Tool::None;
    for (Tool t : {Tool::Wall, Tool::Slab, Tool::Door, Tool::Window, Tool::Column, Tool::Beam, Tool::Roof, Tool::Stair,
             Tool::Railing, Tool::Object})
        if (favouriteTool(t) == key)
            tool = t;
    if (tool == Tool::None)
        return false;
    if (tool == Tool::Object) { // the object first: choosing it starts the tool
        const QJsonObject o = favourite.value("object").toObject();
        if (!chooseObject(o.value("id").toString(), o.value("params").toObject()))
            return false;
        if (!o.value("version").toString().isEmpty())
            setObjectVersion(o.value("id").toString(), o.value("version").toString());
    } else if (m_tool != tool) {
        setTool(tool);
    }
    const QJsonObject fields = favourite.value("fields").toObject();
    for (auto it = fields.begin(); it != fields.end(); ++it) {
        QWidget* w = m_toolOptions->findChild<QWidget*>(it.key());
        if (auto* combo = qobject_cast<QComboBox*>(w)) {
            int i = combo->findData(it.value().toString());
            if (i < 0)
                i = combo->findText(it.value().toString());
            if (i >= 0)
                combo->setCurrentIndex(i);
        } else if (auto* spin = qobject_cast<QDoubleSpinBox*>(w)) {
            spin->setValue(it.value().toDouble());
        } else if (auto* ispin = qobject_cast<QSpinBox*>(w)) {
            ispin->setValue(it.value().toInt());
        } else if (auto* check = qobject_cast<QCheckBox*>(w)) {
            check->setChecked(it.value().toBool());
        }
    }
    updateToolPreview();
    return true;
}

QStringList MainWindow::favouriteNames(bool forThisTool) const
{
    QStringList out;
    const QJsonObject all = m_settings.value("favourites").toObject();
    for (auto it = all.begin(); it != all.end(); ++it)
        if (!forThisTool || it.value().toObject().value("tool").toString() == favouriteTool(m_tool))
            out << it.key();
    return out;
}

bool MainWindow::saveFavourite(const QString& name)
{
    if (favouriteTool(m_tool).isEmpty() || name.trimmed().isEmpty())
        return false;
    QJsonObject all = m_settings.value("favourites").toObject();
    all.insert(name.trimmed(), captureToolSettings());
    const QJsonObject r = bridge("set_project_settings", {QString::fromUtf8(QJsonDocument(
        QJsonObject{{"favourites", all}}).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    m_settings = r.value("settings").toObject();
    setWindowModified(isDirty());
    m_status->showMessage(tr("Favourite %1 saved").arg(name.trimmed()));
    return true;
}

bool MainWindow::applyFavourite(const QString& name)
{
    const QJsonObject favourite = m_settings.value("favourites").toObject().value(name).toObject();
    if (favourite.isEmpty() || !applyToolSettings(favourite))
        return false;
    m_status->showMessage(tr("Favourite %1").arg(name));
    return true;
}

bool MainWindow::deleteFavourite(const QString& name)
{
    QJsonObject all = m_settings.value("favourites").toObject();
    if (!all.contains(name))
        return false;
    all.remove(name);
    const QJsonObject r = bridge("set_project_settings", {QString::fromUtf8(QJsonDocument(
        QJsonObject{{"favourites", all}}).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool())
        return false;
    m_settings = r.value("settings").toObject();
    setWindowModified(isDirty());
    return true;
}

bool MainWindow::resizeSelection(double factor)
{
    const QJsonObject r = bridge("resize_elements", {jsonList(m_selection), QString(), QString(),
        QString::number(factor, 'g', 17)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not resize: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

bool MainWindow::autoDimension(double offset)
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select the walls to dimension"));
        return false;
    }
    const QJsonObject r = bridge("auto_dimension", {jsonList(m_selection), QString::number(offset, 'g', 17)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n dimension chain(s) added", nullptr, r.value("guids").toArray().size()));
    return true;
}

bool MainWindow::gridDimension(double offset)
{
    if (m_levels->activeStorey().isEmpty()) {
        m_status->showMessage(tr("Open a plan view first"));
        return false;
    }
    const QJsonObject r = bridge("grid_dimension", {m_levels->activeStorey(),
        QString::number(offset, 'g', 17), QStringLiteral("auto")});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n grid dimension chain(s) added", nullptr, 1));
    return true;
}

bool MainWindow::pickUpSettings()
{
    if (m_selection.size() != 1) {
        m_status->showMessage(tr("Select one element to pick up its settings"));
        return false;
    }
    const QJsonObject r = bridge("pick_up", {m_selection.first()});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    m_pickedUp = r;
    m_status->showMessage(tr("Picked up the settings of %1: select others and inject them (Ctrl+Alt+V)")
                              .arg(r.value("name").toString()));
    return true;
}

bool MainWindow::injectSettings()
{
    if (m_pickedUp.isEmpty()) {
        m_status->showMessage(tr("Pick up an element's settings first (Ctrl+Alt+C)"));
        return false;
    }
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("inject", {jsonList(m_selection),
        QString::fromUtf8(QJsonDocument(m_pickedUp).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n element(s) took the settings", nullptr, r.value("changed").toInt()));
    return true;
}

bool MainWindow::setJunctions(const QString& mode)
{
    if (m_selection.isEmpty())
        return false;
    const QJsonObject r = bridge("set_junctions", {jsonList(m_selection), mode});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    afterEdit(r);
    m_status->showMessage(tr("%n join(s) changed", nullptr, r.value("changed").toInt()));
    return true;
}

void MainWindow::curveWallCommand()
{
    if (m_selection.size() != 1 || m_viewport->typeOf(m_selection[0]) != QLatin1String("IfcWall")) {
        m_status->showMessage(tr("Select one straight wall first"));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Curve wall"));
    auto* form = new QFormLayout(&dialog);
    auto* radius = new QDoubleSpinBox(&dialog);
    radius->setObjectName(QStringLiteral("curveRadius"));
    radius->setRange(0.1, 1000.0);
    radius->setDecimals(2);
    radius->setValue(10.0);
    radius->setSuffix(tr(" m"));
    auto* side = new QComboBox(&dialog);
    side->setObjectName(QStringLiteral("curveSide"));
    side->addItem(tr("Left of the drawn line"), QStringLiteral("left"));
    side->addItem(tr("Right of the drawn line"), QStringLiteral("right"));
    form->addRow(tr("Radius:"), radius);
    form->addRow(tr("Side:"), side);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QJsonObject r = bridge("curve_wall", {m_selection[0], QString::number(radius->value(), 'g', 17),
                                                side->currentData().toString()});
    if (!r.value("ok").toBool()) {
        showError(tr("Curve wall"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    setSelection({r.value("guid").toString()});
    m_status->showMessage(tr("Wall curved with radius %1 m").arg(QString::number(radius->value(), 'f', 2)));
}

void MainWindow::straightenWallCommand()
{
    if (m_selection.size() != 1 || m_viewport->typeOf(m_selection[0]) != QLatin1String("IfcWall")) {
        m_status->showMessage(tr("Select one curved wall first"));
        return;
    }
    const QJsonObject r = bridge("straighten_wall", {m_selection[0]});
    if (!r.value("ok").toBool()) {
        showError(tr("Straighten wall"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    setSelection({r.value("guid").toString()});
    m_status->showMessage(tr("Wall straightened"));
}

bool MainWindow::flipWalls(const QStringList& guids)
{
    if (guids.isEmpty())
        return false;
    const QJsonObject r = bridge("flip_walls", {jsonList(guids)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    afterEdit(r);
    refreshSnapData();
    m_status->showMessage(tr("%n wall(s) flipped", nullptr, r.value("changed").toInt()));
    return true;
}

void MainWindow::updateFromLibrary(bool all)
{
    const QString guids = all ? QString() : jsonList(m_selection);
    const QJsonObject pending = bridge("library_updates", {guids});
    // "outdated" counts placed objects (those of outdated saved versions too); "versions" the saved
    // versions (D100), which update even when nothing uses them.
    const int outdated = pending.value("outdated").toInt();
    const int versions = pending.value("versions").toInt();
    if (pending.value("ok").toBool() && outdated == 0 && versions == 0) {
        m_status->showMessage(tr("The placed objects already match the library"));  // nothing to do: not an error
        return;
    }
    const QJsonObject r = bridge("update_from_library", {guids});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not update from the library"), r.value("error").toString());
        return;
    }
    afterEdit(r);
    QStringList done;
    if (outdated > 0)
        done << tr("%n placed object(s)", nullptr, outdated);
    if (versions > 0)
        done << tr("%n saved version(s)", nullptr, versions);
    m_status->showMessage(tr("Updated from the library: %1").arg(done.join(QStringLiteral("; "))));
}

bool MainWindow::confirmDeletePlacedDrawings(const QStringList& guids)
{
    QStringList sheets; // tell the architect before a sheet keeps a broken view
    for (const auto& value : bridge("sheets").value("sheets").toArray()) {
        const QJsonObject sheet = value.toObject();
        for (const auto& view : sheet.value("views").toArray())
            if (guids.contains(view.toObject().value("drawing").toString())
                && !sheets.contains(sheet.value("number").toString()))
                sheets << sheet.value("number").toString();
    }
    if (sheets.isEmpty())
        return true;
    return QMessageBox::question(this, tr("Delete drawing"),
               tr("This drawing is placed on sheet(s) %1. Delete it and remove it from those sheets?")
                   .arg(sheets.join(QStringLiteral(", "))),
               QMessageBox::Yes | QMessageBox::No, QMessageBox::No) == QMessageBox::Yes;
}

bool MainWindow::deleteSelection()
{
    if (m_selection.isEmpty())
        return false;
    if (!confirmDeletePlacedDrawings(m_selection))
        return false;
    const QJsonObject r = bridge("delete_elements", {jsonList(m_selection)});
    if (!r.value("ok").toBool())
        showError(tr("Could not delete"), r.value("error").toString());
    afterEdit(r);
    return r.value("ok").toBool();
}

void MainWindow::solidBatchFromSets()
{
    const QJsonObject sets = m_settings.value("selection_sets").toObject();
    if (sets.isEmpty()) {
        showError(tr("Solid operation"), tr("Save a selection set in Find & Select first."));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Solid operation on selection sets"));
    auto* form = new QFormLayout(&dialog);
    auto* targets = new QComboBox(&dialog);
    targets->setObjectName(QStringLiteral("solidTargetSet"));
    auto* tools = new QComboBox(&dialog);
    tools->setObjectName(QStringLiteral("solidToolSet"));
    auto* op = new QComboBox(&dialog);
    op->setObjectName(QStringLiteral("solidOperator"));
    for (const QString& name : sets.keys()) {
        targets->addItem(name, name);
        tools->addItem(name, name);
    }
    tools->addItem(tr("Current selection"), QStringLiteral("__selection__"));
    op->addItem(tr("Cut (difference)"), QStringLiteral("DIFFERENCE"));
    op->addItem(tr("Intersection"), QStringLiteral("INTERSECTION"));
    op->addItem(tr("Union"), QStringLiteral("UNION"));
    form->addRow(tr("Target set"), targets);
    form->addRow(tr("Tool set"), tools);
    form->addRow(tr("Operation"), op);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    if (dialog.exec() != QDialog::Accepted)
        return;

    const QString targetName = targets->currentData().toString();
    const QString toolName = tools->currentData().toString();
    if (toolName == targetName) {
        showError(tr("Solid operation"), tr("Choose a different tool set (or the current selection)."));
        return;
    }
    const QJsonObject targetReply = bridge("selection_set_members", {targetName});
    if (!targetReply.value("ok").toBool()) {
        showError(tr("Solid operation"), targetReply.value("error").toString());
        return;
    }
    QStringList toolGuids;
    if (toolName == QLatin1String("__selection__")) {
        toolGuids = m_selection;
    } else {
        const QJsonObject toolReply = bridge("selection_set_members", {toolName});
        if (!toolReply.value("ok").toBool()) {
            showError(tr("Solid operation"), toolReply.value("error").toString());
            return;
        }
        toolGuids.clear();
        for (const auto& value : toolReply.value("guids").toArray())
            toolGuids << value.toString();
    }
    QStringList targetGuids;
    for (const auto& value : targetReply.value("guids").toArray())
        targetGuids << value.toString();
    if (targetGuids.isEmpty() || toolGuids.isEmpty()) {
        showError(tr("Solid operation"), tr("Both the target set and the tool set must contain elements."));
        return;
    }
    const QJsonObject result = bridge("boolean_batch",
        {jsonList(targetGuids), jsonList(toolGuids), op->currentData().toString()});
    if (!result.value("ok").toBool())
        showError(tr("Solid operation"), result.value("error").toString());
    afterEdit(result);
}

bool MainWindow::solidOperate(const QString& op)
{
    if (m_selection.size() < 2) {
        showError(tr("Solid operation"), tr("Select at least two elements: the target first, then the tools."));
        return false;
    }
    const QJsonObject result = bridge("boolean_elements",
        {m_selection.at(0), jsonList(m_selection.mid(1)), op});
    if (!result.value("ok").toBool())
        showError(tr("Solid operation"), result.value("error").toString());
    afterEdit(result);
    return result.value("ok").toBool();
}

bool MainWindow::treeHasGuid(const QString& guid) const
{
    return m_tree->itemFor(guid) != nullptr;
}

void MainWindow::applyGeometry(const QJsonObject& geometry)
{
    QStringList changed, removed;
    for (const auto& g : geometry.value("changed").toArray())
        changed << g.toString();
    for (const auto& g : geometry.value("removed").toArray())
        removed << g.toString();
    if (changed.isEmpty() && removed.isEmpty())
        return;
    m_viewport->removeElements(removed);
    if (!changed.isEmpty()) {
        MeshChunk chunk;
        bool none = false;
        QString error;
        bool fetched = false;
        {
            StepTimer _(m_timings, "fetchMeshes");
            fetched = fetchElementMeshes(PythonEngine::instance(), changed, &chunk, &none, &error);
        }
        if (!fetched)
            showError(tr("Could not update the 3D view"), error);
        else if (!none) {
            StepTimer _(m_timings, "replaceElements");
            m_viewport->replaceElements(chunk);
        }
    }
    {
        StepTimer _(m_timings, "refreshTree");
        m_tree->refreshTree(bridge("spatial_tree")); // elements can appear or disappear
    }
    QStringList kept;
    for (const QString& g : std::as_const(m_selection))
        if (!removed.contains(g))
            kept << g;
    m_tree->selectGuids(kept);
    if (kept != m_selection)
        setSelection(kept);
}


void MainWindow::afterEdit(const QJsonObject& result)
{
    if (m_diagramView) // D396: they belong to the model as it was
        showDiagram(QString());
    { StepTimer _(m_timings, "applyGeometry"); applyGeometry(result.value("geometry").toObject()); }
    { StepTimer _(m_timings, "refreshLevels"); refreshLevels(); }
    if (!m_warnedInconsistent && bridge("state").value("inconsistent").toBool()) {
        m_warnedInconsistent = true;
        showError(tr("The model may be inconsistent"),
            tr("An edit failed and could not be undone. Save a copy if you need it, then reopen the file."));
    }
    { StepTimer _(m_timings, "refreshSnapData"); refreshSnapData(); } // undo/redo can add or remove walls and grid lines
    { StepTimer _(m_timings, "refreshLayers"); refreshLayers(); }
    { StepTimer _(m_timings, "refreshAnnotations"); refreshAnnotations(); }
    { StepTimer _(m_timings, "refreshNorthArrow"); refreshNorthArrow(); }
    { StepTimer _(m_timings, "refreshDrawings"); refreshDrawings(); }
    { StepTimer _(m_timings, "refreshSheets"); refreshSheets(); }
    StepTimer stateTimer(m_timings, "stateAndNames");
    const QJsonObject s = bridge("state");
    m_undo->setEnabled(s.value("can_undo").toBool());
    m_redo->setEnabled(s.value("can_redo").toBool());
    setWindowModified(s.value("dirty").toBool());
    m_tree->updateNames(bridge("spatial_tree")); // names can change through edits and undo
    // Defer the panel rebuild: this can run from inside the panel's own itemChanged handler.
    QMetaObject::invokeMethod(this, &MainWindow::refreshProperties, Qt::QueuedConnection);
    if (m_schedules)
        m_schedules->modelChanged();
    if (!m_traceMode.isEmpty() && m_traceTimer) // D98: the traced plan follows the model, after a pause
        m_traceTimer->start();
    refreshUndoHistory(); // names a new step and lists the steps
    notePolicy();
}

// ---------------------------------------------------------------- D102 phase 2: live agents and review

void MainWindow::startAgentLive()
{
    if (m_agentLive || qEnvironmentVariableIsSet("KIMBIM_NO_LIVE_AGENT"))
        return;
    const QJsonObject r = bridge("agent_live_start");
    m_agentLive = r.value("ok").toBool();
    if (m_agentLive) {
        m_status->setAgentStatus(tr("Agent: live"), true);
    } else {
        m_status->setAgentStatus(QString(), false);
        const QString error = r.value("error").toString();
        if (!error.isEmpty()) // a read-only or failed session: say why, not just leave the bar empty
            m_status->showMessage(tr("The agent session could not start: %1").arg(error));
    }
}

bool MainWindow::ensureAgentLive()
{
    if (m_agentLive)
        return true;
    startAgentLive();
    if (m_agentLive)
        return true;
    showError(tr("Agent session"),
        tr("The agent session is not running, so this proposal can't be reviewed. Check that the project is "
           "not open read-only, then try again."));
    return false;
}

void MainWindow::stopAgentLive()
{
    bridge("live_collab_stop"); // a live session belongs to the document being closed or replaced
    bridge("agent_live_stop"); // unconditionally: a stale host must not outlive the window
    m_agentLive = false;
    m_status->setAgentStatus(QString(), false);
    m_proposalBar->setProposals(QJsonArray());
}

void MainWindow::pollAgentLive()
{
    if (m_loading || m_snapPending)
        return; // a 100k snap worker owns the interpreter; poll again next tick
    static bool runningRequest = false; // the busy dialog's processEvents() can re-enter this timer
    if (m_agentLive && !runningRequest) {
        const QJsonObject pending = bridge("agent_live_pending");
        const QJsonObject request = pending.value("request").toObject();
        if (!request.isEmpty()) {
            const QString tool = request.value(QStringLiteral("tool")).toString();
            const bool heavy = request.value(QStringLiteral("writes")).toBool()
                || tool == QLatin1String("snapshot.take") || tool == QLatin1String("checks.run")
                || tool == QLatin1String("checks.ids_report") || tool == QLatin1String("versions.diff")
                || tool == QLatin1String("versions.export") || tool == QLatin1String("models.update")
                || tool == QLatin1String("task.finish");
            std::unique_ptr<QProgressDialog> busy;
            runningRequest = true;
            if (request.value(QStringLiteral("app")).toBool()) { // D390: the app answers, after asking the user
                const QJsonObject answer = agentAppRequest(tool, request.value(QStringLiteral("args")).toObject());
                bridge("agent_live_app_answer", {request.value("id").toString(),
                    QString::fromUtf8(QJsonDocument(answer).toJson(QJsonDocument::Compact))});
            }
            if (heavy) { // a write or a render can take seconds: say what the app is doing
                busy = std::make_unique<QProgressDialog>(tr("NicBim is working on the agent's request..."),
                    QString(), 0, 0, this);
                busy->setWindowTitle(tr("Agent"));
                busy->setWindowModality(Qt::ApplicationModal);
                busy->setCancelButton(nullptr);
                busy->setMinimumDuration(0);
                busy->setAutoClose(false);
                busy->show();
                QApplication::processEvents();
            }
            const QJsonObject run = bridge("agent_live_run", {request.value("id").toString()});
            if (busy)
                busy->close();
            runningRequest = false;
            if (!run.value("busy").toBool())
                applyAgentResult(run);
        }
    }
    if (++m_agentPollTicks % 8 == 0) { // twice a second is enough for the review bar
        // Proposals are task files in the open project: shown even when the live host could not start,
        // so a proposal is never invisible (Review will try to start the session on demand).
        const QJsonObject listed = bridge("agent_proposals");
        m_proposalBar->setProposals(listed.value("proposals").toArray());
    }
}

void MainWindow::pollLiveCollab()
{
    if (m_loading || m_snapPending)
        return;
    static bool running = false; // a reload below can re-enter the event loop
    if (running)
        return;
    running = true;
    const QJsonObject result = bridge("live_collab_pending");
    running = false;
    if (!result.value("ok").toBool()) {
        const QString error = result.value("error").toString();
        if (!error.isEmpty())
            m_status->showMessage(tr("Live session: %1").arg(error));
        return;
    }
    const QJsonObject ui = result.value("ui").toObject();
    const QString reload = ui.value("reload").toString();
    if (reload.isEmpty())
        return;

    // A remote operation wrote the session records to the working IFC. Keep the selection across
    // the reload and tell the runtime when the model is ready.
    const QStringList selection = m_selection;
    auto finished = std::make_shared<QMetaObject::Connection>();
    auto failed = std::make_shared<QMetaObject::Connection>();
    *finished = connect(this, &MainWindow::loadFinished, this,
        [this, selection, finished, failed](int, bool stopped) {
            disconnect(*finished);
            disconnect(*failed);
            if (stopped)
                return;
            if (!selection.isEmpty())
                applySelection(selection, QStringLiteral("replace"));
            bridge("live_collab_reloaded");
            refreshProject();
        });
    *failed = connect(this, &MainWindow::loadFailed, this, [this, finished, failed](const QString& error) {
        disconnect(*finished);
        disconnect(*failed);
        m_status->showMessage(tr("Live session: %1").arg(error));
    });
    openFile(reload);
}

void MainWindow::applyAgentResult(const QJsonObject& result)
{
    const QJsonObject ui = result.value("ui").toObject();
    if (ui.contains("reload") && !ui.value("reload").toString().isEmpty()) {
        const QJsonArray view = ui.value("view").toArray();
        if (!view.isEmpty()) { // D240: the call's view commands apply to the model it switched to
            auto connection = std::make_shared<QMetaObject::Connection>();
            *connection = connect(this, &MainWindow::loadFinished, this, [this, view, connection](int, bool stopped) {
                disconnect(*connection);
                if (!stopped)
                    applyViewCommands(view);
            });
        }
        openFile(ui.value("reload").toString()); // a task switched option: load the model it now shows
        return;
    }
    if (ui.contains("geometry")) {
        QJsonObject edit;
        edit.insert(QStringLiteral("geometry"), ui.value("geometry"));
        afterEdit(edit);
    }
    if (ui.value("select").isArray()) {
        QStringList guids;
        for (const QJsonValue& g : ui.value("select").toArray())
            guids << g.toString();
        applySelection(guids, QStringLiteral("replace"));
    }
    if (ui.value("refresh").toBool())
        refreshProject();
    applyViewCommands(ui.value("view").toArray());
}

void MainWindow::applyViewCommands(const QJsonArray& commands)
{
    // D240: view commands from agent tools (views.apply/save, view.hide/isolate/show_all/zoom). They change
    // what the window shows, never the model, and run after the edit and the selection.
    for (const QJsonValue& value : commands) {
        const QJsonObject command = value.toObject();
        const QString action = command.value("action").toString();
        QStringList guids;
        for (const QJsonValue& g : command.value("elements").toArray())
            guids << g.toString();
        if (action == QLatin1String("apply"))
            applyView(command.value("name").toString());
        else if (action == QLatin1String("save"))
            saveView(command.value("name").toString());
        else if (action == QLatin1String("hide"))
            m_viewport->setHidden(guids, true);
        else if (action == QLatin1String("isolate"))
            m_viewport->isolate(guids);
        else if (action == QLatin1String("show_all"))
            m_viewport->showAll();
        else if (action == QLatin1String("fit")) {
            if (guids.isEmpty())
                m_viewport->fitAll();
            else
                m_viewport->fitTo(guids);
        } else if (action == QLatin1String("style")) { // D250: the View menu's modes, through their actions
            static const std::pair<const char*, const char*> modes[] = {{"lines_only", "actionLinesOnly"},
                {"white_model", "actionWhiteModel"}, {"sketch", "actionSketchStyle"}, {"xray", "actionXray"},
                {"shadows", "actionShadows"}};
            for (const auto& [key, name] : modes)
                if (command.contains(QLatin1String(key)))
                    if (auto* a = findChild<QAction*>(QLatin1String(name)))
                        a->setChecked(command.value(QLatin1String(key)).toBool());
            if (command.contains(QLatin1String("perspective")) && m_viewport && !m_viewport->isPlanView()
                && m_viewport->isPerspective() != command.value(QLatin1String("perspective")).toBool())
                if (auto* a = findChild<QAction*>(QStringLiteral("actionPerspective")))
                    a->trigger();
        } else if (action == QLatin1String("camera")) {
            showWalkthroughCamera(command);
        } else if (action == QLatin1String("trace")) {
            setTraceMode(command.value("mode").toString());
        } else if (action == QLatin1String("section_box")) {
            Bnd_Box box;
            if (!guids.isEmpty()) {
                box = m_viewport->boundsOf(guids);
                if (!box.IsVoid())
                    box.Enlarge(0.1);
            } else if (!command.value("off").toBool()) {
                const QJsonArray lo = command.value("min").toArray(), hi = command.value("max").toArray();
                if (lo.size() == 3 && hi.size() == 3) {
                    box.Update(lo[0].toDouble(), lo[1].toDouble(), lo[2].toDouble());
                    box.Update(hi[0].toDouble(), hi[1].toDouble(), hi[2].toDouble());
                }
            }
            setSectionBox(box);
        }
    }
}

void MainWindow::setSectionBox(const Bnd_Box& bounds)
{
    // D217: the box is six cut planes, each with the standard drag handle; a void box removes it.
    // D250: also the agent's view.section_box.
    if (!m_viewport)
        return;
    CutSettings& settings = m_cuts[m_viewport];
    for (int i = int(settings.planes.size()) - 1; i >= 0; --i)
        if (isSectionBoxPlane(settings.planes[i]))
            settings.planes.removeAt(i);
    if (settings.selectedPlane >= settings.planes.size())
        settings.selectedPlane = -1;
    if (!bounds.IsVoid()) {
        double x0, y0, z0, x1, y1, z1;
        bounds.Get(x0, y0, z0, x1, y1, z1);
        auto add = [&](const QString& name, const gp_Pnt& point, const gp_Dir& normal,
                       const gp_Dir& direction, CutPlane::Kind kind) {
            CutPlane plane;
            plane.name = name.toStdString();
            plane.point = point;
            plane.normal = normal;
            plane.direction = direction;
            plane.kind = kind;
            settings.planes.append(plane);
        };
        add(QStringLiteral("Section box: ") + tr("X min"), gp_Pnt(x0, 0, 0), gp_Dir(1, 0, 0),
            gp_Dir(0, 1, 0), CutPlane::Kind::Vertical);
        add(QStringLiteral("Section box: ") + tr("X max"), gp_Pnt(x1, 0, 0), gp_Dir(-1, 0, 0),
            gp_Dir(0, 1, 0), CutPlane::Kind::Vertical);
        add(QStringLiteral("Section box: ") + tr("Y min"), gp_Pnt(0, y0, 0), gp_Dir(0, 1, 0),
            gp_Dir(1, 0, 0), CutPlane::Kind::Vertical);
        add(QStringLiteral("Section box: ") + tr("Y max"), gp_Pnt(0, y1, 0), gp_Dir(0, -1, 0),
            gp_Dir(1, 0, 0), CutPlane::Kind::Vertical);
        add(QStringLiteral("Section box: ") + tr("Z min"), gp_Pnt(0, 0, z0), gp_Dir(0, 0, 1),
            gp_Dir(1, 0, 0), CutPlane::Kind::Horizontal);
        add(QStringLiteral("Section box: ") + tr("Z max"), gp_Pnt(0, 0, z1), gp_Dir(0, 0, -1),
            gp_Dir(1, 0, 0), CutPlane::Kind::Horizontal);
        settings.selectedPlane = int(settings.planes.size()) - 1; // the top face, its handle shown
        m_status->showMessage(tr("Section box: drag the selected face's handle; the other faces are in the Cut planes panel"));
    }
    if (m_sectionBox) {
        const QSignalBlocker block(m_sectionBox);
        m_sectionBox->setChecked(!bounds.IsVoid());
    }
    settings.box = false;
    settings.bounds = Bnd_Box();
    applyCutsTo(m_viewport, settings);
    pushCutPlanesToPanel();
}

void MainWindow::reviewProposal(const QString& task)
{
    if (!ensureAgentLive())
        return;
    const QJsonObject r = bridge("agent_proposal", {task});
    const QJsonObject p = r.value("proposal").toObject();
    if (!r.value("ok").toBool() || p.isEmpty()) {
        m_status->showMessage(r.value("error").toString());
        return;
    }
    const QString base = p.value(QStringLiteral("base_option")).toString();
    if (!base.isEmpty() && base != m_currentOption) {
        auto connection = std::make_shared<QMetaObject::Connection>();
        *connection = connect(this, &MainWindow::loadFinished, this,
            [this, task, connection](int, bool stopped) {
                disconnect(*connection);
                if (!stopped)
                    reviewProposal(task); // now on the base option: compare against it
            });
        if (!switchOption(base))
            disconnect(*connection);
        return;
    }
    ProposalDialog dialog([this](const char* fn, const QStringList& args) { return bridge(fn, args); }, p, this);
    connect(&dialog, &ProposalDialog::elementActivated, this, [this](const QString& guid) {
        m_viewport->selectGuids({guid});
        setSelection({guid});
        m_viewport->fitTo({guid});
    });
    const int result = dialog.exec();
    if (dialog.rejected())
        rejectProposal(task);
    else if (result == QDialog::Accepted)
        acceptProposal(task, dialog.resolutions());
}

void MainWindow::acceptProposal(const QString& task, const QJsonObject& resolutions)
{
    if (!ensureAgentLive())
        return;
    const QJsonObject r = bridge("agent_proposal", {task});
    const QJsonObject p = r.value("proposal").toObject();
    if (!r.value("ok").toBool() || p.isEmpty()) {
        showError(tr("Could not accept the proposal"), r.value("error").toString());
        return;
    }
    const QString base = p.value(QStringLiteral("base_option")).toString();
    if (!base.isEmpty() && base != m_currentOption) {
        auto connection = std::make_shared<QMetaObject::Connection>();
        *connection = connect(this, &MainWindow::loadFinished, this,
            [this, task, resolutions, connection](int, bool stopped) {
                disconnect(*connection);
                if (!stopped)
                    acceptProposal(task, resolutions); // now on the base option
            });
        if (!switchOption(base))
            disconnect(*connection);
        return;
    }
    const QString option = p.value(QStringLiteral("option")).toString();
    const QJsonObject preview = bridgeInBackground("combine_preview",
        {option, QString::fromUtf8(QJsonDocument(resolutions).toJson(QJsonDocument::Compact))},
        tr("Preparing the proposal...\nLarge models can take a few minutes."));
    if (!preview.value(QStringLiteral("ok")).toBool()) {
        showError(tr("Could not accept the proposal"), preview.value(QStringLiteral("error")).toString());
        return;
    }
    if (preview.value(QStringLiteral("status")).toString() == QLatin1String("up_to_date")) {
        m_status->showMessage(tr("This proposal is already in the base option"));
        return;
    }
    if (!preview.value(QStringLiteral("unresolved")).toArray().isEmpty()) {
        // The bar's Accept shortcut can also reach a proposal with conflicts: show the same review
        // window (changes and conflicts), not a second, different dialog.
        ProposalDialog dialog([this](const char* fn, const QStringList& args) { return bridge(fn, args); }, p, this);
        connect(&dialog, &ProposalDialog::elementActivated, this, [this](const QString& guid) {
            m_viewport->selectGuids({guid});
            setSelection({guid});
            m_viewport->fitTo({guid});
        });
        const int result = dialog.exec();
        if (dialog.rejected())
            rejectProposal(task);
        else if (result == QDialog::Accepted)
            acceptProposal(task, dialog.resolutions());
        return;
    }
    const QJsonObject accepted = bridge("agent_accept",
        {task, QString::fromUtf8(QJsonDocument(resolutions).toJson(QJsonDocument::Compact))});
    if (!accepted.value("ok").toBool()) {
        showError(tr("Could not accept the proposal"), accepted.value("error").toString());
        return;
    }
    m_proposalBar->setProposals(QJsonArray());
    const QString path = accepted.value(QStringLiteral("path")).toString();
    if (!path.isEmpty())
        openFile(path);
    refreshProject();
    m_status->showMessage(tr("Accepted the agent's proposal"));
}

void MainWindow::rejectProposal(const QString& task)
{
    if (!ensureAgentLive())
        return;
    const QJsonObject rejected = bridge("agent_reject", {task});
    if (!rejected.value("ok").toBool()) {
        showError(tr("Could not reject the proposal"), rejected.value("error").toString());
        return;
    }
    const QString path = rejected.value("path").toString();
    if (!path.isEmpty())
        openFile(path);
    refreshProject();
    m_status->showMessage(tr("Rejected the agent's proposal"));
}

QJsonObject MainWindow::assistantConfig()
{
    QJsonArray selection;
    for (const QString& guid : m_selection)
        selection.append(guid);
    return {{QStringLiteral("provider"), m_prefs.value(QStringLiteral("assistant_provider")).toString()},
            {QStringLiteral("model"), m_prefs.value(QStringLiteral("assistant_model")).toString()},
            {QStringLiteral("base_url"), m_prefs.value(QStringLiteral("assistant_base_url")).toString()},
            {QStringLiteral("selection"), selection},
            {QStringLiteral("view"), currentViewKey()},
            // The model may change between messages: send the current option/head/counts and the delta
            // since the previous turn. The Assistant panel adds the stored session id (D111).
            {QStringLiteral("project_context"), true}};
}

void MainWindow::connectAgentDialog()
{
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Connect an AI agent"));
    dialog.resize(680, 440);
    auto* layout = new QVBoxLayout(&dialog);
    auto* intro = new QLabel(tr("Choose your AI client, then copy this configuration. Restart the client or "
                                "reload its MCP servers afterwards."), &dialog);
    intro->setWordWrap(true);
    layout->addWidget(intro);
    auto* client = new QComboBox(&dialog);
    client->addItem(QStringLiteral("Claude Desktop"), QStringLiteral("claude-desktop"));
    client->addItem(QStringLiteral("Claude Code"), QStringLiteral("claude-code"));
    client->addItem(QStringLiteral("opencode"), QStringLiteral("opencode"));
    layout->addWidget(client);
    auto* text = new QPlainTextEdit(&dialog);
    text->setReadOnly(true);
    text->setLineWrapMode(QPlainTextEdit::NoWrap);
    layout->addWidget(text, 1);
    auto* row = new QHBoxLayout;
    auto* copy = new QPushButton(tr("Copy"), &dialog);
    auto* close = new QPushButton(tr("Close"), &dialog);
    row->addWidget(copy);
    row->addStretch(1);
    row->addWidget(close);
    layout->addLayout(row);
    connect(close, &QPushButton::clicked, &dialog, &QDialog::accept);
    const QString project = documentState().value(QStringLiteral("path")).toString();
    const auto refresh = [this, client, text, project] {
        const QJsonObject r = bridge("agent_connect_info", {client->currentData().toString(), project});
        text->setPlainText(r.value("ok").toBool() ? r.value(QStringLiteral("text")).toString()
                                                  : r.value(QStringLiteral("error")).toString());
    };
    connect(client, &QComboBox::currentIndexChanged, &dialog, refresh);
    connect(copy, &QPushButton::clicked, &dialog, [text] {
        QApplication::clipboard()->setText(text->toPlainText());
    });
    refresh();
    dialog.exec();
}

bool MainWindow::nativeEvent(const QByteArray& eventType, void* message, qintptr* result)
{
    if (TitleBar::nativeEvent(this, m_titleBar, eventType, message, result)) // D75: the custom title bar
        return true;
    return QMainWindow::nativeEvent(eventType, message, result);
}

bool MainWindow::isDirty() const
{
    QString error;
    return PythonEngine::instance().callJson("state", {}, &error).object().value("dirty").toBool();
}

QJsonObject MainWindow::documentState()
{
    m_document = bridge("document_state");
    return m_document;
}

bool MainWindow::hasUnversionedWork()
{
    return bridge("project_state").value("unversioned").toBool();
}

bool MainWindow::save()
{
    const QJsonObject doc = documentState();
    if (doc.value("read_only").toBool() || doc.value("untitled").toBool()) {
        if (m_quiet)
            return false; // never a dialog in quiet mode
        saveAsDialog();
        return !isDirty();
    }
    maybeAutoVersion();
    const QJsonObject r = bridge("save_document");
    if (!r.value("ok").toBool()) {
        showError(tr("Could not save"), r.value("error").toString());
        return false;
    }
    afterSave();
    return true;
}

// D72: an automatic version every N saves or N minutes, when the preference asks for it.
void MainWindow::maybeAutoVersion()
{
    if (!m_versioned || m_prefs.autoVersion() == QLatin1String("off") || !hasUnversionedWork())
        return;
    ++m_savesSinceVersion;
    const bool due = m_prefs.autoVersion() == QLatin1String("saves")
        ? m_savesSinceVersion >= m_prefs.autoVersionEvery()
        : m_sinceVersion.elapsed() >= qint64(m_prefs.autoVersionEvery()) * 60000;
    if (due)
        commitVersion(tr("Automatic version"));
}

void MainWindow::afterSave()
{
    afterEdit();
    refreshProject();
    m_status->showMessage(tr("Saved %1").arg(documentState().value("name").toString()));
}

bool MainWindow::saveAs(const QString& path)
{
    const bool ifc = QFileInfo(path).suffix().compare(QLatin1String("ifc"), Qt::CaseInsensitive) == 0;
    // Saving a model as a .nic for the first time makes its first version: minutes on large models.
    const QJsonObject r = ifc ? bridge("save_as_ifc", {path})
        : bridgeInBackground("save_as_nic", {path}, tr("Saving %1...").arg(QFileInfo(path).fileName()));
    if (!r.value("ok").toBool()) {
        showError(tr("Could not save"), r.value("error").toString());
        return false;
    }
    m_path = path;
    rememberRecent(path);
    afterSave();
    return true;
}

void MainWindow::saveAsDialog()
{
    QString selected;
    const QString current = m_document.value("path").toString();
    const QString start = current.isEmpty()
        ? QDir(m_prefs.defaultProjectFolder()).filePath(QStringLiteral("Untitled.nic")) : current;
    const QString path = QFileDialog::getSaveFileName(this, tr("Save As"), start,
        tr("NicBim project (*.nic);;IFC file (*.ifc)"), &selected);
    if (!path.isEmpty())
        saveAs(path);
}

bool MainWindow::saveAsFolder(const QString& folder)
{
    const QJsonObject r = bridgeInBackground("save_as_folder", {folder}, tr("Saving %1...").arg(QFileInfo(folder).fileName()));
    if (!r.value("ok").toBool()) {
        showError(tr("Could not save the project folder"), r.value("error").toString());
        return false;
    }
    rememberRecent(folder);
    afterSave();
    return true;
}

bool MainWindow::enableVersioning(const QString& folder, const QString& message)
{
    const QJsonObject r = bridgeInBackground("save_as_folder", {folder, message.isEmpty() ? tr("Initial import") : message},
        tr("Saving the first version..."));
    if (!r.value("ok").toBool()) {
        showError(tr("Could not enable versioning"), r.value("error").toString());
        return false;
    }
    afterSave();
    m_status->showMessage(tr("Versioning enabled: first version saved"));
    return true;
}

bool MainWindow::exportIfc(const QString& path)
{
    const QJsonObject r = bridgeInBackground("export_ifc", {path},
        tr("Exporting the IFC...\nLarge models can take a few minutes."));
    if (!r.value("ok").toBool()) {
        showError(tr("Could not export"), r.value("error").toString());
        return false;
    }
    m_status->showMessage(tr("Exported %1").arg(QFileInfo(path).fileName()));
    return true;
}

namespace {

QString lossText(const QJsonObject& loss)
{
    QStringList lines;
    const auto describe = [](const QJsonObject& o) {
        const QString name = o.value("name").toString();
        return QStringLiteral("%1%2 [%3]").arg(o.value("class").toString(),
            name.isEmpty() ? QString() : QStringLiteral(" \"%1\"").arg(name), o.value("guid").toString());
    };
    const auto value = [](const QJsonValue& v) {
        return v.isNull() || v.isUndefined() ? QStringLiteral("(none)")
                                             : QString::fromUtf8(QJsonDocument(QJsonArray{v}).toJson(QJsonDocument::Compact).mid(1).chopped(1));
    };
    for (const auto& v : loss.value("dropped").toArray())
        lines << MainWindow::tr("Dropped: %1").arg(describe(v.toObject()));
    for (const auto& v : loss.value("reclassed").toArray())
        lines << MainWindow::tr("Becomes %1: %2").arg(v.toObject().value("to").toString(), describe(v.toObject()));
    for (const auto& v : loss.value("attributes").toArray()) {
        const QJsonObject o = v.toObject();
        lines << MainWindow::tr("%1: %2 %3 → %4").arg(describe(o), o.value("attribute").toString(),
            value(o.value("before")), value(o.value("after")));
    }
    for (const auto& v : loss.value("properties").toArray()) {
        const QJsonObject o = v.toObject();
        lines << MainWindow::tr("%1: %2 %3 → %4").arg(describe(o), o.value("property").toString(),
            value(o.value("before")), value(o.value("after")));
    }
    for (const auto& v : loss.value("materials").toArray())
        lines << MainWindow::tr("Materials change: %1").arg(describe(v.toObject()));
    for (const auto& v : loss.value("unmapped").toArray()) {
        const QJsonObject o = v.toObject();
        lines << MainWindow::tr("No place for %1 of %2 #%3: %4").arg(o.value("attribute").toString(),
            o.value("class").toString(), QString::number(o.value("id").toInt()), value(o.value("before")));
    }
    return lines.join(QLatin1Char('\n'));
}

} // namespace

bool MainWindow::changeSchema(const QString& target, const QString& path, bool acceptLoss)
{
    // D241: never silent. A project commits the change as a version of its own and reloads; a plain IFC is
    // written to a new file, which is then opened (the file opened first keeps its schema).
    const QJsonObject r = bridgeInBackground("change_schema",
        {target, path, QString(), acceptLoss ? QStringLiteral("1") : QString()},
        tr("Converting the model to %1...").arg(target));
    if (!r.value("ok").toBool() && r.value("needs_confirm").toBool()) {
        if (m_quiet)
            return false; // tests and the self-test never convert with losses unasked
        const QJsonObject loss = r.value("loss").toObject();
        int total = 0;
        for (const auto& v : loss.value("totals").toObject())
            total += v.toInt();
        QMessageBox box(this);
        box.setIcon(QMessageBox::Warning);
        box.setWindowTitle(tr("Change IFC schema"));
        box.setText(tr("%1 has no place for some of this model's data: %n item(s) would be dropped or changed.",
                        nullptr, total).arg(target));
        box.setInformativeText(tr("Open Details for the list. In a project the current version keeps everything."));
        box.setDetailedText(lossText(loss));
        QPushButton* convert = box.addButton(tr("Convert anyway"), QMessageBox::DestructiveRole);
        box.addButton(QMessageBox::Cancel);
        box.exec();
        if (box.clickedButton() != convert)
            return false;
        return changeSchema(target, path, true);
    }
    if (!r.value("ok").toBool()) {
        showError(tr("Change IFC schema"), r.value("error").toString());
        return false;
    }
    const QString open = r.value("open").toString();
    const QString reload = r.value("reload").toString();
    if (!open.isEmpty())
        openPath(open);
    else if (!reload.isEmpty()) {
        endCompare();
        openFile(reload);
        refreshProject();
    }
    m_status->showMessage(tr("Converted from %1 to %2: %3 products, %4 types")
                              .arg(r.value("from").toString(), r.value("to").toString())
                              .arg(r.value("after").toObject().value("products").toInt())
                              .arg(r.value("after").toObject().value("types").toInt()));
    return true;
}

void MainWindow::changeSchemaDialog()
{
    const QJsonObject info = bridge("schema_info");
    if (!info.value("ok").toBool()) {
        showError(tr("Change IFC schema"), info.value("error").toString());
        return;
    }
    QStringList targets;
    for (const auto& t : info.value("targets").toArray())
        targets << t.toString();
    const bool versioned = bridge("project_state").value("versioned").toBool();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Change IFC schema"));
    auto* layout = new QVBoxLayout(&dialog);
    layout->addWidget(new QLabel(tr("This model is %1.").arg(info.value("schema").toString()), &dialog));
    auto* choice = new QComboBox(&dialog);
    choice->setObjectName(QStringLiteral("schemaTarget"));
    choice->addItems(targets);
    auto* form = new QFormLayout;
    form->addRow(tr("Convert to:"), choice);
    layout->addLayout(form);
    auto* note = new QLabel(versioned
            ? tr("The converted model is saved as a new version; later versions use the new schema. "
                 "Save a version of your changes first.")
            : tr("The converted model is written to a new file, which then opens. This file keeps its schema."),
        &dialog);
    note->setWordWrap(true);
    layout->addWidget(note);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    layout->addWidget(buttons);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QString target = choice->currentText();
    QString path;
    if (!versioned) {
        // An untitled model (or an office template's internal copy) suggests the Documents folder.
        const QJsonObject doc = bridge("document_state");
        const QFileInfo current(doc.value("path").toString());
        const bool untitled = doc.value("untitled").toBool() || doc.value("path").toString().isEmpty();
        const QString folder = untitled ? QStandardPaths::writableLocation(QStandardPaths::DocumentsLocation)
                                        : current.absolutePath();
        const QString base = untitled ? tr("Untitled") : current.completeBaseName();
        const QString suggested = folder + QLatin1Char('/') + base + QLatin1Char('-') + target + QStringLiteral(".ifc");
        path = QFileDialog::getSaveFileName(this, tr("Save the %1 model as").arg(target), suggested,
            tr("IFC files (*.ifc)"));
        if (path.isEmpty())
            return;
    }
    changeSchema(target, path);
}

void MainWindow::saveAsFolderDialog()
{
    const QString folder = QFileDialog::getExistingDirectory(this, tr("Choose an empty folder for the project"),
        m_prefs.defaultProjectFolder());
    if (!folder.isEmpty())
        saveAsFolder(folder);
}

void MainWindow::newProjectDialog()
{
    const QJsonObject listing = bridge("templates", {m_prefs.templatesFolder()});
    const QJsonArray list = listing.value("templates").toArray();
    if (list.size() <= 1 || m_quiet) {
        newProject();
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("New project"));
    auto* layout = new QVBoxLayout(&dialog);
    layout->addWidget(new QLabel(tr("Start from a template:"), &dialog));
    auto* choices = new QListWidget(&dialog);
    choices->setObjectName(QStringLiteral("templateList"));
    for (const auto& v : list) {
        const QJsonObject t = v.toObject();
        auto* item = new QListWidgetItem(t.value("builtin").toBool() ? tr("NicBim default")
            : QStringLiteral("%1  (%2)").arg(t.value("name").toString(), t.value("modified").toString()), choices);
        item->setData(Qt::UserRole, t.value("path").toString());
    }
    choices->setCurrentRow(0);
    layout->addWidget(choices);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(choices, &QListWidget::itemDoubleClicked, &dialog, &QDialog::accept);
    layout->addWidget(buttons);
    if (dialog.exec() == QDialog::Accepted && choices->currentItem())
        newFromTemplate(choices->currentItem()->data(Qt::UserRole).toString());
}

bool MainWindow::saveAsTemplate(const QString& name, bool replace)
{
    QJsonObject r = bridge("save_template", {m_prefs.templatesFolder(), name, replace ? QStringLiteral("1") : QString()});
    if (!r.value("ok").toBool() && r.value("exists").toBool() && !m_quiet
        && QMessageBox::question(this, tr("Save as template"), tr("A template called %1 exists. Replace it?").arg(name))
               == QMessageBox::Yes)
        r = bridge("save_template", {m_prefs.templatesFolder(), name, QStringLiteral("1")});
    if (!r.value("ok").toBool()) {
        if (!r.value("exists").toBool())
            showError(tr("Could not save the template"), r.value("error").toString());
        return false;
    }
    m_status->showMessage(tr("Template %1 saved").arg(name));
    return true;
}

void MainWindow::saveAsTemplateDialog()
{
    bool ok = false;
    const QString name = QInputDialog::getText(this, tr("Save as template"),
        tr("Template name (saved in %1):").arg(QDir::toNativeSeparators(m_prefs.templatesFolder())),
        QLineEdit::Normal, QString(), &ok);
    if (ok && !name.trimmed().isEmpty())
        saveAsTemplate(name.trimmed());
}

void MainWindow::projectSettingsDialog()
{
    ProjectSettingsDialog dialog(m_settings, bridge("project_settings").value("kept").toBool(), this);
    const QJsonObject tables = bridge("graphics_tables").value("tables").toObject();
    dialog.setRenovationPresets(tables.value("renovation_styles").toObject().keys());
    if (m_policyLocked.contains(QStringLiteral("project")))
        dialog.lockFields({QStringLiteral("lengthUnit"), QStringLiteral("areaUnit"), QStringLiteral("seaLevel")});
    if (m_policyLocked.contains(QStringLiteral("rules")))
        dialog.lockFields({QStringLiteral("partialDuplicates")});
    if (dialog.exec() == QDialog::Accepted && !dialog.changes().isEmpty() && setProjectSettings(dialog.changes()))
        m_status->showMessage(tr("Project settings changed"));
}

void MainWindow::preferencesDialog()
{
    PreferencesDialog dialog(m_prefs, this);
    if (dialog.exec() == QDialog::Accepted)
        applyPreferences();
}

void MainWindow::applyPreferences()
{
    m_prefs.save();
    Viewport::setScrollMode(Viewport::scrollModeFrom(m_prefs.scrollNavigation())); // D89
    applyViewPreferences(); // D92: the field of view and the home view
    applyTitleBarPreferences(); // D92: which controls the title bar holds
    m_palette->setTools(m_prefs.toolbarTools()); // D407
    bridge("set_author", {m_prefs.authorName(), m_prefs.authorEmail()});
    applyDrawingPrefs();
    applyThemePreference();
    applyNetworkPreferences();
    applyFolderPreferences();
    restartGitFetchTimer();
    restartRecoveryTimer();
    applyLibraryPaths(); // D86: the office library may have changed
}

void MainWindow::restartRecoveryTimer()
{
    m_recoveryTimer.stop();
    if (!m_quiet && m_prefs.recoveryMinutes() > 0)
        m_recoveryTimer.start(m_prefs.recoveryMinutes() * 60000);
}

bool MainWindow::writeRecovery()
{
    return bridge("write_recovery").value("ok").toBool();
}

QJsonArray MainWindow::recoveries()
{
    return bridge("recoveries").value("items").toArray();
}

bool MainWindow::recoverFrom(const QString& id)
{
    if (!prepareToOpen())
        return false;
    const QJsonObject r = bridge("recover", {id});
    if (!r.value("ok").toBool()) {
        showError(tr("Could not recover the work"), r.value("error").toString());
        return false;
    }
    openFile(r.value("path").toString());
    return true;
}

void MainWindow::offerRecovery()
{
    if (m_quiet)
        return; // never a dialog in quiet mode
    for (const auto& v : recoveries()) {
        const QJsonObject item = v.toObject();
        const QString what = item.value("name").toString().isEmpty() ? tr("an untitled project") : item.value("name").toString();
        const QString when = QLocale().toString(QDateTime::fromSecsSinceEpoch(qint64(item.value("time").toDouble())), QLocale::ShortFormat);
        const auto answer = QMessageBox::question(this, tr("Recover unsaved work"),
            tr("NicBim closed unexpectedly. Recover your work on %1 from %2?").arg(what, when),
            QMessageBox::Yes | QMessageBox::Discard, QMessageBox::Yes);
        if (answer == QMessageBox::Yes)
            return void(recoverFrom(item.value("id").toString()));
        bridge("discard_recovery", {item.value("id").toString()});
    }
}

void MainWindow::loadProjectSettings()
{
    m_settings = bridge("project_settings").value("settings").toObject();
    m_hiddenLayers.clear();
    m_lockedLayers.clear();
    for (const auto& l : m_settings.value("hidden_layers").toArray())
        m_hiddenLayers.insert(l.toString());
    for (const auto& l : m_settings.value("locked_layers").toArray())
        m_lockedLayers.insert(l.toString());
    const QSignalBlocker block(m_cutHeight);
    m_cutHeight->setValue(m_settings.value("plan_cut_height").toDouble(1.2));
    m_cutLabel->setText(formatLength(m_cutHeight->value()));
    applySun(); // D96: the project's sun
    if (m_library) { // D100: this project's last used versions
        refreshObjectLabels();
        loadObjectVersion();
    }
    units::setProjectArea(m_settings.value("area_unit").toString(QStringLiteral("m²")));
    units::setProject(m_settings.value("length_unit").toString(QStringLiteral("m")),
        m_settings.value("length_decimals").toInt(2)); // every length field follows
    { // D232: typed absolute coordinates are measured from the user origin
        const QJsonArray origin = m_settings.value("user_origin").toArray();
        Tracker::setUserOrigin(origin.size() == 2 ? QPointF(origin.at(0).toDouble(), origin.at(1).toDouble()) : QPointF());
    }
    if (m_draftTool) { // D92: typed lengths (and a rectangle's width;height) in the project unit
        const QString unit = m_settings.value("length_unit").toString(QStringLiteral("m"));
        const double intoMetres = unitToMetres(unit);
        m_draftTool->setLengthFactor(m_prefs.typedLengthUnit() == QLatin1String("project") ? intoMetres : 1.0);
    }
}

void MainWindow::reloadProjectSettings()
{
    loadProjectSettings();
    refreshLayers(); // the layers' states, then the purpose's graphics
    refreshAnnotations();
}

bool MainWindow::setProjectSettings(const QJsonObject& changes)
{
    const QJsonObject r = bridge("set_project_settings",
        {QString::fromUtf8(QJsonDocument(changes).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    m_settings = r.value("settings").toObject();
    setWindowModified(isDirty());
    refreshGraphics();
    if (changes.contains("sun"))
        applySun();
    notePolicy();
    return true;
}

void MainWindow::applySun()
{
    const QJsonObject s = bridge("sun_state");
    const QJsonArray d = s.value("direction").toArray();
    if (d.size() == 3 && m_viewport)
        m_viewport->scene()->setSunDirection(d[0].toDouble(), d[1].toDouble(), d[2].toDouble());
}

void MainWindow::sunDialog()
{
    // D96: Archicad's Sun: by azimuth and altitude, or for a place, date and time.
    const QJsonObject current = m_settings.value("sun").toObject();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Sun"));
    dialog.setObjectName(QStringLiteral("sunDialog"));
    auto* form = new QFormLayout(&dialog);
    auto* mode = new QComboBox(&dialog);
    mode->setObjectName(QStringLiteral("sunMode"));
    mode->addItem(tr("By azimuth and altitude"), QStringLiteral("custom"));
    mode->addItem(tr("By place, date and time"), QStringLiteral("time"));
    mode->setCurrentIndex(std::max(0, mode->findData(current.value("mode").toString(QStringLiteral("custom")))));
    form->addRow(tr("Sun:"), mode);
    auto number = [&](const char* name, double value, double lo, double hi, int decimals, const QString& suffix) {
        auto* s = new QDoubleSpinBox(&dialog);
        s->setObjectName(QLatin1String(name));
        s->setRange(lo, hi);
        s->setDecimals(decimals);
        s->setSuffix(suffix);
        s->setValue(value);
        return s;
    };
    auto* azimuth = number("sunAzimuth", current.value("azimuth").toDouble(135), 0, 360, 1, QStringLiteral(" °"));
    auto* altitude = number("sunAltitude", current.value("altitude").toDouble(40), 0, 90, 1, QStringLiteral(" °"));
    auto* latitude = number("sunLatitude", current.value("latitude").toDouble(-34.9), -90, 90, 4, QStringLiteral(" °"));
    auto* longitude = number("sunLongitude", current.value("longitude").toDouble(-56.2), -180, 180, 4, QStringLiteral(" °"));
    auto* offset = number("sunUtcOffset", current.value("utc_offset").toDouble(-3), -14, 14, 1, QStringLiteral(" h"));
    auto* when = new QDateTimeEdit(QDateTime(QDate::fromString(current.value("date").toString(QStringLiteral("2026-12-21")), Qt::ISODate),
        QTime::fromString(current.value("time").toString(QStringLiteral("15:00")), QStringLiteral("HH:mm"))), &dialog);
    when->setObjectName(QStringLiteral("sunWhen"));
    when->setDisplayFormat(QStringLiteral("yyyy-MM-dd HH:mm"));
    form->addRow(tr("Azimuth (clockwise from north):"), azimuth);
    form->addRow(tr("Altitude:"), altitude);
    form->addRow(tr("Latitude:"), latitude);
    form->addRow(tr("Longitude:"), longitude);
    form->addRow(tr("Date and time:"), when);
    form->addRow(tr("Hours from UTC:"), offset);
    auto show = [&] {
        const bool custom = mode->currentData().toString() == QLatin1String("custom");
        for (QWidget* w : {static_cast<QWidget*>(azimuth), static_cast<QWidget*>(altitude)})
            form->setRowVisible(w, custom);
        for (QWidget* w : {static_cast<QWidget*>(latitude), static_cast<QWidget*>(longitude),
                 static_cast<QWidget*>(when), static_cast<QWidget*>(offset)})
            form->setRowVisible(w, !custom);
    };
    connect(mode, &QComboBox::currentIndexChanged, &dialog, show);
    show();
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    if (dialog.exec() != QDialog::Accepted)
        return;
    setSun(QJsonObject{{"mode", mode->currentData().toString()}, {"azimuth", azimuth->value()},
        {"altitude", altitude->value()}, {"latitude", latitude->value()}, {"longitude", longitude->value()},
        {"date", when->date().toString(Qt::ISODate)}, {"time", when->time().toString(QStringLiteral("HH:mm"))},
        {"utc_offset", offset->value()}});
}

void MainWindow::sunAnimationDialog()
{
    if (!m_viewport) {
        m_status->showMessage(tr("Open a 3D view first"));
        return;
    }
    const QJsonObject current = m_settings.value("sun").toObject();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Sun animation"));
    auto* form = new QFormLayout(&dialog);
    auto* start = new QTimeEdit(QTime::fromString(
        current.value("time").toString(QStringLiteral("09:00")), QStringLiteral("HH:mm")), &dialog);
    start->setObjectName(QStringLiteral("sunAnimationStart"));
    start->setDisplayFormat(QStringLiteral("HH:mm"));
    auto* end = new QTimeEdit(QTime(17, 0), &dialog);
    end->setObjectName(QStringLiteral("sunAnimationEnd"));
    end->setDisplayFormat(QStringLiteral("HH:mm"));
    auto* step = new QSpinBox(&dialog);
    step->setObjectName(QStringLiteral("sunAnimationStep"));
    step->setRange(1, 240);
    step->setValue(30);
    step->setSuffix(tr(" min"));
    auto* width = new QSpinBox(&dialog);
    width->setRange(128, 8192);
    width->setValue(1280);
    auto* height = new QSpinBox(&dialog);
    height->setRange(128, 8192);
    height->setValue(720);
    auto* folder = new QLineEdit(&dialog);
    auto* browse = new QToolButton(&dialog);
    browse->setText(tr("..."));
    auto* folderRow = new QHBoxLayout;
    folderRow->addWidget(folder);
    folderRow->addWidget(browse);
    auto* folderWidget = new QWidget(&dialog);
    folderWidget->setLayout(folderRow);
    form->addRow(tr("From:"), start);
    form->addRow(tr("To:"), end);
    form->addRow(tr("Every:"), step);
    form->addRow(tr("Width (px):"), width);
    form->addRow(tr("Height (px):"), height);
    form->addRow(tr("Folder:"), folderWidget);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    form->addRow(buttons);
    connect(browse, &QToolButton::clicked, &dialog, [&] {
        const QString chosen = QFileDialog::getExistingDirectory(&dialog, tr("Sun animation folder"), folder->text());
        if (!chosen.isEmpty())
            folder->setText(chosen);
    });
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QString destination = folder->text().trimmed();
    if (destination.isEmpty()) {
        destination = QFileDialog::getExistingDirectory(this, tr("Sun animation folder"));
        if (destination.isEmpty())
            return;
    }
    const QJsonObject r = bridge("sun_frames", {start->time().toString(QStringLiteral("HH:mm")),
                                                end->time().toString(QStringLiteral("HH:mm")),
                                                QString::number(step->value())});
    if (!r.value("ok").toBool()) {
        showError(tr("Sun animation"), r.value("error").toString());
        return;
    }
    const QJsonArray frames = r.value("frames").toArray();
    QProgressDialog progress(tr("Rendering the sun animation..."), tr("Cancel"), 0, int(frames.size()), this);
    progress.setWindowModality(Qt::WindowModal);
    int written = 0;
    for (const auto& value : frames) {
        if (progress.wasCanceled())
            break;
        const QJsonObject frame = value.toObject();
        const QJsonArray direction = frame.value("direction").toArray();
        if (direction.size() == 3)
            m_viewport->scene()->setSunDirection(direction[0].toDouble(), direction[1].toDouble(), direction[2].toDouble());
        progress.setLabelText(tr("Frame %1 of %2 (%3)")
            .arg(written + 1).arg(frames.size()).arg(frame.value("time").toString()));
        const QImage image = m_viewport->renderImage(width->value(), height->value());
        const QString file = QDir(destination).filePath(
            QStringLiteral("sun-%1.png").arg(written, 3, 10, QLatin1Char('0')));
        if (!image.isNull() && image.save(file))
            written++;
        progress.setValue(written);
        QApplication::processEvents();
    }
    applySun(); // put the project's own sun back
    m_status->showMessage(tr("%n sun frame(s) written to %1", nullptr, written)
        .arg(QDir::toNativeSeparators(destination)));
}

bool MainWindow::setSun(const QJsonObject& sun)
{
    if (!setProjectSettings(QJsonObject{{"sun", sun}}))
        return false;
    const QJsonObject s = bridge("sun_state");
    m_status->showMessage(tr("Sun at %1° azimuth, %2° altitude").arg(s.value("azimuth").toDouble(), 0, 'f', 1)
                              .arg(s.value("altitude").toDouble(), 0, 'f', 1));
    return true;
}

QString MainWindow::formatLength(double metres) const
{
    const QString unit = m_settings.value("length_unit").toString(QStringLiteral("m"));
    return QLocale().toString(metres * unitFactor(unit), 'f', m_settings.value("length_decimals").toInt(2))
        + QLatin1Char(' ') + unit;
}

QString MainWindow::formatArea(double squareMetres) const
{
    // D92: the project's area unit (m²/cm²/mm²).
    const QString unit = m_settings.value("area_unit").toString(QStringLiteral("m²"));
    return QLocale().toString(squareMetres * areaFactor(unit), 'f', m_settings.value("length_decimals").toInt(2))
        + QLatin1Char(' ') + unit;
}

void MainWindow::saveLayerStates()
{
    if (!bridge("document_state").value("kept").toBool())
        return; // an IFC edited directly keeps no settings: showing a layer isn't unsaved work there
    QStringList hidden(m_hiddenLayers.begin(), m_hiddenLayers.end()), locked(m_lockedLayers.begin(), m_lockedLayers.end());
    hidden.sort();
    locked.sort();
    setProjectSettings({{"hidden_layers", QJsonArray::fromStringList(hidden)},
                        {"locked_layers", QJsonArray::fromStringList(locked)}});
}

bool MainWindow::maybeSave()
{
    if (m_quiet || !isDirty())
        return true; // quiet/self-test mode never shows a modal dialog
    const auto answer = QMessageBox::warning(this, tr("Unsaved changes"),
        tr("The model has unsaved changes. Save them?"),
        QMessageBox::Save | QMessageBox::Discard | QMessageBox::Cancel, QMessageBox::Save);
    if (answer == QMessageBox::Save)
        return save();
    return answer == QMessageBox::Discard;
}

void MainWindow::addPropertyDialog(const QString& pset)
{
    bool ok = false;
    const QString prop = QInputDialog::getText(this, tr("Add property"), tr("Property name in %1:").arg(pset),
        QLineEdit::Normal, QString(), &ok);
    if (!ok || prop.trimmed().isEmpty())
        return;
    const QString value = QInputDialog::getText(this, tr("Add property"), tr("Value:"), QLineEdit::Normal, QString(), &ok);
    if (ok)
        applyPropertyEdit(pset, prop.trimmed(), QJsonValue(value));
}

void MainWindow::addPropertySetDialog()
{
    QString ifcClass;
    const QJsonObject m = bridge("properties_multi", {jsonList(m_selection)});
    if (!m.value("types").toArray().isEmpty())
        ifcClass = m.value("types").toArray().first().toString();
    QStringList names;
    for (const auto& n : bridge("pset_templates", {ifcClass}).value("names").toArray())
        names << n.toString();
    bool ok = false;
    const QString pset = QInputDialog::getItem(this, tr("Add property set"), tr("Property set (standard or custom):"),
        names, 0, /*editable=*/true, &ok);
    if (ok && !pset.trimmed().isEmpty())
        addPropertyDialog(pset.trimmed());
}


void MainWindow::onOpened(const QJsonObject& info)
{
    StepTimer openedTimer(m_timings, "onOpened");
    m_types->clear();
    m_warnedInconsistent = false;
    m_undo->setEnabled(false);
    m_redo->setEnabled(false);
    m_currentView.clear();
    // The heavy panels (settings, project header, levels, model tree, layers, graphics, annotations,
    // drawings) wait until the model has loaded. On a 100k-object model they cost seconds each;
    // doing them here would hold the first mesh chunk behind them and the first frame would be
    // minutes away.
    m_needsOpenRefresh = true;
    m_status->showMessage(tr("Loading %1 (%2)...").arg(QFileInfo(m_path).fileName(), info.value("schema").toString()));
    updateLoadProgress(tr("Loading %1 (%2)...").arg(QFileInfo(m_path).fileName(), info.value("schema").toString()));
}

void MainWindow::startOpenTask(quint64 token, std::function<QJsonObject()> job,
    std::function<void(const QJsonObject&)> apply)
{
    ++m_openPending;
    runBridgeAsync(std::move(job),
        [this, token, apply = std::move(apply)](const QJsonObject& data) {
            if (token == m_openToken)
                apply(data);
        },
        [this, token] {
            if (token != m_openToken)
                return; // a newer model owns the window
            if (--m_openPending == 0)
                completeOpen(token);
        });
}

void MainWindow::finishOpen(quint64 token)
{
    StepTimer _(m_timings, "finishOpen");
    m_status->showMessage(tr("Preparing the model tree and graphics..."));
    updateLoadProgress(tr("Preparing the model tree and graphics..."));
    {
        StepTimer _(m_timings, "finish:settings");
        loadProjectSettings();
    }
    {
        StepTimer _(m_timings, "finish:levels");
        const QSignalBlocker block(m_levels); // the active-level handler would refresh everything below
        refreshLevels();
    }
    updateCutSliderRange();
    applyWorkPlane();
    applyCuts();
    {
        StepTimer _(m_timings, "finish:layers");
        refreshLayerState();
    }
    refreshUnderlays(); // D85: their layers' states
    {
        StepTimer _(m_timings, "finish:annotations");
        refreshAnnotations();
    }
    {
        StepTimer _(m_timings, "finish:drawings");
        refreshDrawings();
    }
    {
        StepTimer _(m_timings, "finish:sheets");
        refreshSheets();
    }

    // The three expensive reads run in the background; the window keeps painting and the model is
    // already visible. `completeOpen` emits loadFinished when all three have been applied.
    startOpenTask(token, [] {
        const QJsonObject state = bridgeCall("project_state");
        const QJsonObject history = state.value("versioned").toBool()
            ? bridgeCall("history", {QStringLiteral("200")})
            : QJsonObject();
        return QJsonObject{{"project", state}, {"history", history}, {"document", bridgeCall("document_state")}};
    }, [this](const QJsonObject& r) {
        const QJsonObject doc = r.value("document").toObject();
        m_document = doc;
        applyProjectState(r.value("project").toObject(), r.value("history").toObject(), doc);
    });
    startOpenTask(token, [] {
        return bridgeCall("spatial_tree");
    }, [this](const QJsonObject& tree) {
        m_tree->setTree(tree);
    });
    startOpenTask(token, [] {
        return bridgeCall("graphics_state");
    }, [this](const QJsonObject& state) {
        applyGraphics(state);
    });
    if (m_openPending == 0)
        completeOpen(token);
}

void MainWindow::completeOpen(quint64 token)
{
    if (token != m_openToken)
        return;
    closeLoadProgress();
    rebuildLinkWatch(); // D140: this model's links
    m_needsOpenRefresh = false;
    m_status->showMessage(tr("%n element(s) loaded in %1 s", nullptr, m_openElements)
                                 .arg(double(m_loadTimer.elapsed()) / 1000.0, 0, 'f', 1));
    startAgentLive(); // D102 phase 2: the project is open and ready for live commands
    emit loadFinished(m_openElements, false);
    if (std::exchange(m_askImportStatus, false)) // D74: after the other load-finished work
        QMetaObject::invokeMethod(this, &MainWindow::askImportStatus, Qt::QueuedConnection);
}

void MainWindow::onChunk(const MeshChunk& chunk)
{
    if (!m_loading)
        return; // a stopped load's late chunk
    const bool first = m_viewport->batchCount() == 0;
    {
        StepTimer _(m_timings, "chunk:addBatch");
        m_viewport->addBatch(new ElementBatch(chunk));
    }
    m_loadedElements += chunk.elementCount();
    m_status->showMessage(tr("Loading... %n element(s)", nullptr, m_loadedElements));
    updateLoadProgress(tr("Loading... %n element(s)", nullptr, m_loadedElements));
    if (first) {
        StepTimer _(m_timings, "chunk:fitAll");
        m_viewport->fitAll();
        emit firstChunkShown();
    }
}

void MainWindow::onFinished(int elements, bool stopped)
{
    m_loading = false;
    if (stopped)
        closeLoadProgress(); // a stopped load never reaches completeOpen
    if (!stopped) {
        m_viewport->fitAll();
        if (m_needsOpenRefresh) {
            const quint64 token = ++m_openToken;
            m_openPending = 0;
            m_openElements = elements;
            finishOpen(token);
            return; // completeOpen emits loadFinished
        }
        m_status->showMessage(tr("%n element(s) loaded in %1 s", nullptr, elements)
                                     .arg(double(m_loadTimer.elapsed()) / 1000.0, 0, 'f', 1));
        startAgentLive(); // D102 phase 2: the project is open and ready for live commands
    }
    emit loadFinished(elements, stopped);
    if (std::exchange(m_askImportStatus, false) && !stopped) // D74: after the other load-finished work
        QMetaObject::invokeMethod(this, &MainWindow::askImportStatus, Qt::QueuedConnection);
}

void MainWindow::onFailed(const QString& error)
{
    m_loading = false;
    closeLoadProgress();
    m_needsOpenRefresh = false;
    ++m_openToken; // ignore a previous model's background panels
    m_openPending = 0;
    stopAgentLive();
    showError(tr("Could not open the model"), error);
    emit loadFailed(error);
}

} // namespace kimbim
