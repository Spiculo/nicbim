// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QDate>
#include <QPointer>
#include <QElapsedTimer>
#include <QJsonArray>
#include <QTimer>
#include <QHash>
#include <QSet>
#include <QJsonArray>
#include <QJsonObject>
#include <QPointF>
#include <QVector>

#include <functional>
#include <memory>
#include <QImage>
#include <optional>
#include <QJsonValue>
#include <QStringList>
#include <QJsonObject>
#include <QMainWindow>

#include "Cuts.h"
#include "DockLayout.h"
#include "MaterialsDialog.h"
#include "Preferences.h"
#include <QThread>

#include <Bnd_Box.hxx>

class QAction;
class QDialog;
class QDragEnterEvent;
class QDropEvent;
class QPrinter;
class QFileSystemWatcher;
class QProgressDialog;
namespace kimbim {

class CutPlanesPanel;
class InputAidsController;
class Tracker;
}
class QMenu;
class QDoubleSpinBox;

class QComboBox;
class QCheckBox;
class QSpinBox;
class QToolBar;
class QToolButton;
class QActionGroup;
class QMenuBar;
class QSlider;
class QLabel;
class QDoubleSpinBox;
class QLineEdit;

namespace kimbim {

class LevelsBar;
class TitleBar;
class ToolPalette;
class StatusStrip;
class ToolOptionsBar;
class Scene;
class ViewHost;
class DrawingsPanel;
class FindSelectPanel;
class LibraryPanel;
class ObjectSettingsDialog;
class ChecksPanel;
class ConstructionPanel;
class CostPanel;
class ConsolePanel;
class AssistantPanel;
class StudioPanel;
class ProposalBar;
class SheetsPanel;
class SchedulesDialog;
class DrawingView;
class HistoryPanel;
class UndoHistoryPanel;
struct PointPick;
class NodeGraphDialog;
class LayersPanel;
class WallTool;
class PolygonTool;
class HostTool;
class TwoPointTool;
class RotateTool;
class GripTool;
class MeasureController;
class UnderlayPicker;
class UnderlaySnapIndex;
struct UnderlayLines;
struct Underlay;
class ModifyTool;
class DraftTool;
struct WallSegment;
struct Snap;
struct Host;

class ModelLoader;
class ModelTreePanel;
class PropertiesPanel;
class Viewport;
struct MeshChunk;

class MainWindow : public QMainWindow {
    Q_OBJECT
    friend class ObjectSettingsDialog; // D100: its edits go through bridge() and afterEdit()
    friend class ObjectEditorDialog; // D101: so does saving a draft to the project
public:
    // quiet: report errors through signals only (no dialogs), for --self-test and automation.
    explicit MainWindow(QWidget* parent = nullptr, bool quiet = false, int chunkSize = 500);
    ~MainWindow() override;

    void openFile(const QString& path);
    bool isLoading() const { return m_loading; }
    Preferences& preferences() { return m_prefs; }
    // Tests answer the question a change by an agent asks (D390); (title, changes) -> allowed.
    void setAgentConfirm(std::function<bool(const QString&, const QStringList&)> answer) { m_agentConfirm = std::move(answer); }
    DockLayout::Placement newViewPlacement() const
    {
        return m_prefs.newViews() == QLatin1String("window") ? DockLayout::Placement::Floating
                                                             : DockLayout::Placement::AfterCurrent;
    }
    Viewport* viewport() const { return m_viewport; }
    InputAidsController* inputAids() const { return m_inputAids; } // D89: tracker and guides
    ModelTreePanel* treePanel() const { return m_tree; }
    PropertiesPanel* propertiesPanel() const { return m_properties; }
    void setPlanCutHeight(double metres);
    double planCutHeight() const;
    // D91: the plan slice for a level: its own override, else the project setting (1.20 m).
    double planCutForLevel(const QString& storey) const;

    // D95: 3D cut planes, a view state of the 3D view (saved with views; plan tabs unaffected).
    bool addVerticalCut(const QPointF& a, const QPointF& b, const QPointF& keep, double baseZ = 0);
    bool addHorizontalCut(double z);
    bool addObliqueCut(const QPointF& a, const QPointF& b, const QPointF& keep, double degrees, double baseZ = 0);
    bool addFaceCut(const gp_Pnt& point, const gp_Dir& normal);
    QVector<CutPlane> cutPlanes() const;
    int selectedCutPlane() const;
    bool selectCutPlane(int index);
    bool setCutPlaneEnabled(int index, bool on);
    bool setCutPlaneVisible(int index, bool on);
    bool setCutPlaneOffset(int index, double offset);
    bool setCutPlaneAngle(int index, double degrees);
    bool flipCutPlane(int index);
    bool removeCutPlane(int index);
    int availableCutPlaneSlots() const;

    // Selection and editing (M2). Edits apply to every selected element as one undoable step.
    void setSelection(const QStringList& guids);
    QStringList selection() const { return m_selection; }
    bool applyPropertyEdit(const QString& pset, const QString& prop, const QJsonValue& value);
    bool applyName(const QString& name);
    bool removeProperty(const QString& pset, const QString& prop);
    // D50: change the value on the selected elements' types (every element of those types), no dialog.
    bool applyTypeEdit(const QString& pset, const QString& prop, const QJsonValue& value);
    bool resetToType(const QString& pset, const QString& prop);
    bool isDirty() const;
    bool deleteSelection();
    bool solidOperate(const QString& op);
    void solidBatchFromSets();
    bool confirmDeletePlacedDrawings(const QStringList& guids); // asks when a sheet holds one of them
    // Slice 4: new project, levels, plan view.
    bool newProject(); // from NicBim's built-in template
    // D241: convert the open model to IFC4 or IFC4X3 (a project: as its own version; a plain IFC: into `path`).
    // A conversion that would drop or change data asks first (lists it); `acceptLoss` converts anyway.
    bool changeSchema(const QString& target, const QString& path = QString(), bool acceptLoss = false);
    // D72: office templates. "builtin" is NicBim's default; a template opens as an untitled project.
    bool newFromTemplate(const QString& path);
    bool saveAsTemplate(const QString& name, bool replace = false); // false if it exists and wasn't replaced
    bool addLevel(const QString& name, double elevation, bool fitBetween = false); // D92: push above or fit between
    LevelsBar* levelsBar() const { return m_levels; }
    // D85: underlays (Underlays.cpp). File > Place underlay... picks a DXF, PDF or image and places it on
    // the active level; placeUnderlay does the same without dialogs (options as app_bridge.add_underlay).
    void placeUnderlayDialog(const QString& path = {});
    QJsonObject placeUnderlay(const QString& path, const QJsonObject& options);
    void underlaysDialog();
    void refreshUnderlays();
    // Calibrate (two points, then their real distance) or move (from, to) an underlay by clicks in the
    // plan: mode is UnderlayPicker::Mode. finishUnderlayPick applies it (distance in metres for a
    // calibration; asked when not given).
    void startUnderlayPick(const QString& id, int mode);
    bool finishUnderlayPick(std::optional<double> distance = std::nullopt);
    UnderlayPicker* underlayPicker() const { return m_underlayPicker.get(); }
    std::shared_ptr<const UnderlaySnapIndex> underlaySnapIndex() const { return m_underlaySnap; }
    TitleBar* titleBar() const { return m_titleBar; } // D75: menus, level, cuts, title, Versions
    // Modeling tools (M3): one active at a time. Exposed for tests and the self-test, which drive
    // them with work-plane points.
    enum class Tool { None, Wall, Slab, Door, Window, Column, Beam, Grid, Move, Rotate, Stretch, Stair, SlabOpening, PlaceModel, Text, Dimension, Mark, Section, Elevation, Leader, Mirror, Room, Roof, Measure, Split, Trim, Join,
        Line, Polyline, ArcCircle, Rectangle, Fill, // 2D drafting (D84, DraftTools.cpp)
        Tag, NorthArrow, ScaleBar, Cloud, AngleDimension, RadialDimension, LevelDimension, // D87, MarkupTools.cpp
        Object, // D86: a library object (LibraryTools.cpp)
        Railing, CurtainWall, // D88, StairTools.cpp; D109 curtain wall
        Detail, // D116: an enlarged, cropped plan detail
        Area, RoomSeparator }; // D392: an area with its tag; a line that bounds rooms (DraftTools.cpp)
    void setTool(Tool tool);
    Tool tool() const { return m_tool; }
    WallTool* wallTool() const { return m_wallTool; }
    PolygonTool* polygonTool() const { return m_polygonTool; }
    HostTool* hostTool() const { return m_hostTool; }
    TwoPointTool* twoPointTool() const { return m_twoPointTool; }
    RotateTool* rotateTool() const { return m_rotateTool; }
    GripTool* gripTool() const { return m_gripTool; }
    MeasureController* measure() const { return m_measure; } // D79: never edits the model
    // Editing (Slice 6). Walls joined to moved walls follow unless `detach` (Ctrl while clicking).
    bool moveSelection(QPointF delta, bool detach = false);
    bool rotateSelection(QPointF centre, double radians, bool detach = false);
    bool stretchWall(const QString& wall, QPointF p1, QPointF p2);
    bool setWallHeight(const QStringList& walls, double height);
    bool resizeOpening(const QString& guid, double width, double height, double sill);
    // Two-storey houses (Slice 7).
    bool copyToLevel(const QStringList& guids, const QString& storey);
    bool createStair(QPointF start, QPointF towards);
    // D88 (StairTools.cpp): the Stair tool's options choose stair or ramp, its shape (straight, L, U,
    // by sketch: a clicked walking line) and sizes; the Railing tool puts railings on a clicked stair or
    // ramp, or along a clicked path.
    bool createStairSketch(const QVector<QPointF>& walkingLine);
    bool railStairAt(QPointF p);
    bool createRailing(const QVector<QPointF>& path);
    void setStairShape(const QString& kind, const QString& shape, const QString& turn = QStringLiteral("left"));
    bool addSlabOpening(const QVector<QPointF>& outline);
    double heightToNextLevel();
    double workPlaneZ();
    double workPlaneAngle();
    double workPlaneTilt();    // D219: tilt from the level, in degrees
    double workPlaneBearing(); // D219: the tilt direction, in degrees from +X
    gp_Dir workPlaneNormal();  // D219: the upward normal for the current tilt/bearing
    void applyWorkPlane();     // D219: push height, plan rotation and normal to the viewport
    void loadViewWorkPlane(const QString& storey); // W16.1: restore a level's own plane
    void saveViewWorkPlane(); // W16.1: keep the plane on the active level
    void editWorkPlane();
    void editWorkPlaneRotation();
    void editWorkPlaneTilt();
    // Versioned projects (Slice 8, docs/03).
    bool enableVersioning(const QString& folder, const QString& message = QString());
    // D72: files. openPath picks by kind: a folder (project folder), .nic, or .ifc (per preference).
    bool openPath(const QString& path);
    bool openNic(const QString& path, bool readOnly = false);
    bool openIfc(const QString& path);
    // An IFC over the large_ifc_mb preference asks before making a .nic (minutes with the Python
    // decomposer): make it, edit the IFC directly, or cancel. Quiet mode (tests) asks this instead;
    // without it, quiet mode makes the .nic.
    enum class LargeIfc { MakeNic, EditIfc, Cancel };
    void setLargeIfcAnswer(std::function<LargeIfc(const QString& file, double mb)> answer)
    {
        m_largeIfcAnswer = std::move(answer);
    }
    bool openProject(const QString& folder, bool readOnly = false);
    bool saveAsFolder(const QString& folder);
    bool exportIfc(const QString& path);
    bool closeDocument(); // after the unsaved-work question: releases the file's lock
    QJsonObject documentState();
    bool hasUnversionedWork(); // work no version holds yet (Ctrl+S saves the file, not a version)
    // D72: project settings (kept with the .nic / folder, versioned).
    QJsonObject projectSettings() const { return m_settings; }
    // D98: the construction grid's geometry (a project setting); the view and snapping follow.
    bool setConstructionGrid(double spacing, int subdivisions, double angleDegrees, QPointF origin);
    bool saveWallProfile(const QString& shapeGuid, const QString& name); // D97: a complex wall section
    void setSpecialSnapPoints(int divisions, double distance); // D98: user preference, every tool's snapper
    void setTraceMode(const QString& mode); // D98: "below", "above" or "" (off): Trace & Reference
    QString traceMode() const { return m_traceMode; }
    int traceSegments(const QString& storey); // D98: the shown trace's segment count (0: none)
    // D97: Archicad's Favourites: the active tool's settings (its options bar's fields; the library
    // object and its parameters) saved under a name in the project, and applied again.
    QJsonObject captureToolSettings() const;
    bool applyToolSettings(const QJsonObject& favourite);
    bool saveFavourite(const QString& name);
    bool applyFavourite(const QString& name);
    bool deleteFavourite(const QString& name);
    QStringList favouriteNames(bool forThisTool = true) const;
    bool autoDimension(double offset); // D98: the selected walls, `offset` metres out from their faces
    bool gridDimension(double offset); // D166: a dimension chain between the level's grid axes
    void overallDimensionDialog();     // D158: one dimension across the selection's combined bounds
    bool resizeSelection(double factor); // D98: Archicad's Resize, about the selection's middle
    bool placePicture3d(const QString& path, double widthMetres, QPointF at); // D98: Archicad's Picture object
    bool setSun(const QJsonObject& sun);  // D96: the project's sun (sun.py's setting), applied to the 3D light
    void applySun();
    void sunDialog();
    void sunAnimationDialog(); // D198: render frames as the sun moves over a time range
    ConstructionPanel* constructionPanel(); // D411: Model > Construction sequence, created and docked on first use
    bool generateConstruction(const QDate& start, bool replace); // a schedule from the model's elements
    bool importConstruction(const QString& path); // Microsoft Project XML, Primavera XER
    void showConstructionDate(const QDate& date); // the building as it stands that day
    void playConstruction(bool on);
    void stopConstruction(); // the whole model again
    QDate constructionDate() const { return m_constructionDate; } // invalid: not simulating
    bool renderConstruction(const QString& out, double seconds, int fps, const QSize& size); // a video
    CostPanel* costPanel(); // D412: Model > Cost estimate, created and docked on first use
    bool exportCost(const QString& path); // a copy of the model with the bill in it
    void walkthroughDialog(); // D249: camera path through the model, previewed and rendered to a video (Walkthrough.cpp)
    void showWalkthroughCamera(const QJsonObject& camera); // {eye, target, up, fov} in metres
    void setSectionBox(const Bnd_Box& bounds); // D217/D250: six cut planes around `bounds`; void removes the box
    bool pickUpSettings(); // D97: Archicad's eyedropper, from the one selected element
    bool injectSettings(); // and syringe, into the selection
    // D98: Archicad's Grid System on the active level (one undo step).
    bool addGridSystem(QPointF corner, double angleDegrees, const QJsonArray& across, const QJsonArray& along,
        double extension);
    bool setProjectSettings(const QJsonObject& changes); // false (and nothing changes) if refused
    // D102: the engine's settings were replaced (the snapshot server loads a project's settings file):
    // read them again and apply them as an open does (purpose, pens, layers, annotations, sun).
    void reloadProjectSettings();
    // D73: the purpose (pen set, visibility, overrides, layer combination) and the graphics tables.
    bool setPurpose(const QString& name);
    bool setGraphics(const QString& changesJson); // the editors' tables; false (nothing changes) if refused
    void setTrueLineWeights(bool on);
    // The pen for new annotations (the bottom bar's); selected annotations take it too.
    bool setCurrentPen(int pen);
    // Changes the current purpose's pieces (bottom bar "..."); a built-in purpose is copied first as
    // "<name> (modified)", which becomes current. Empty layers: none.
    // An empty renovation filter keeps the purpose's (D74).
    bool customizePurpose(const QString& penSet, const QString& visibility, const QString& overrides, const QString& layers,
        const QString& renovation = QString());
    // D74: the selection's renovation status; the status for new elements; marking elements that have none.
    bool setRenovationStatus(const QString& status);
    bool setStatusForNew(const QString& status);
    bool markUnmarked(const QString& status);
    // Quiet mode: the answer the "mark unmarked elements" question gets when an IFC opens ("" = leave them).
    void setImportStatusAnswer(const QString& status) { m_importStatusAnswer = status; }
    bool setSheetPurpose(const QString& number, const QString& purpose); // "" = the current purpose
    QStringList hiddenLayers() const { return QStringList(m_hiddenLayers.begin(), m_hiddenLayers.end()); }
    QString formatLength(double metres) const;            // in the project's unit and decimals
    QString formatArea(double squareMetres) const;        // D92: in the project's area unit and decimals
    // D72: recovery copies of unsaved work (written every N minutes; offered after a crash).
    bool writeRecovery();
    QJsonArray recoveries();
    bool recoverFrom(const QString& id);
    void offerRecovery(); // asks about each copy (not in quiet mode)
    bool saveVersion(const QString& message);
    // R4 follow-up: push the current option to a Git remote, or fast-forward it from one.
    void pushRemote();
    void pullRemote();
    void gitDialog(int tab = 1);       // 0 Remote, 1 Sync, 2 Options, 3 Clone
    void cloneProjectDialog();
    void applyThemePreference();
    void applyNetworkPreferences();
    void applyFolderPreferences();
    void restartGitFetchTimer();
    void gitAutoFetch();
    void maybeFetchOnOpen();
    void notePolicy();
    void lockProtected(QDialog& dialog, const QString& area);
    void pushQuiet();
    QJsonArray history();
    bool compareWith(const QString& revA, const QString& revB = QStringLiteral("WORKING"));
    void endCompare();
    int compareChangeCount() const;
    bool createOption(const QString& name);
    bool switchOption(const QString& name);
    // Slice 20: milestones (named versions), deleting an option, object history, before/after.
    bool addMilestone(const QString& name, const QString& message = QString());
    bool deleteOption(const QString& name);
    // Slice 22: combine another option into the current one (choices: conflict id -> choice); the
    // combined model opens as unsaved work, coloured by what the other option brought.
    bool combineOptions(const QString& option, const QJsonObject& choices = QJsonObject());
    QJsonObject objectHistory(const QString& guid);
    QJsonObject beforeAfter(const QString& guid, const QString& revA, const QString& revB = QStringLiteral("WORKING"));
    bool discardChanges();
    bool isVersioned() const { return m_versioned; }
    // Layers and views (Slice 11, owner feedback).
    bool createLayer(const QString& name);
    bool assignSelectionToLayer(const QString& layer);
    void setLayerVisible(const QString& layer, bool visible);
    void setLayerLocked(const QString& layer, bool locked);
    bool setActiveLayer(const QString& layer);
    bool saveView(const QString& name);
    bool applyView(const QString& name);
    LayersPanel* layersPanel() const { return m_layersPanel; }
    // Models (Slice 12, owner feedback): a unit drawn once and placed on many levels.
    bool createWorksheet(const QString& name); // D98
    bool worksheetCommand(const char* command, const QStringList& args); // rename_worksheet, delete_worksheet
    // W16: a sketch is a worksheet used as a free 2D drawing surface at a height, then converted.
    void createSketchCommand();
    void convertSketchCommand();
    void updateSketchCommand(); // W16: re-run a sketch's last conversion after its lines changed
    void convert2DCommand();
    void pickLinesCommand(); // W16: trace selected elements onto the active sketch
    void modelLineFromSelectionCommand(); // W12.4: turn 2D lines into 3D model lines
    void symbolicLineFromSelectionCommand(); // W12.4: a view-only line attached to an element
    void matchlineFromSelectionCommand(); // W5.6: mark a line as a matchline
    void newLegendViewCommand(); // W5.7: a free-form legend worksheet
    void placeLegendViewCommand(); // W5.7: place it on a sheet
    void paintFaceCommand(); // W12.5: paint a picked planar face with a material
    void splitFaceCommand(); // W12.5: split a picked planar face into two regions
    void faceBuildCommand(const QString& kind); // W16.4: wall, slab or roof from a picked face
    bool createSketchAt(double z, const QString& name, const QString& source, const QJsonArray& normal = {},
                        const QJsonArray& origin = {}, const QString& host = "",
                        const QString& planeId = "");
    void workPlanesCommand(); // W16: save, list and delete named work planes
    void createAssemblyCommand(); // W4.1: group the selection into an IfcElementAssembly
    void assembliesCommand(); // W4.1: list and delete assemblies
    void dividePartsCommand(); // W4.3: split walls or slabs into parts
    void mergePartsCommand(); // W4.3: restore a divided element
    void togglePartsCommand(); // W4.4: show the parts or the original body
    bool createModel(const QString& name);
    bool placeModelAt(QPointF p, bool turned);
    bool updateModelInstances();
    bool explodeSelectedInstance();
    // Plan annotations (Slice 13): kind "text" (1 point), "dimension" (a, b, line point), "mark".
    bool addAnnotation(const QString& kind, const QVector<QPointF>& points, const QString& text);
    // Sections and elevations (Slice 14, D60/D61; D110 paths). kind "section" or "elevation": the
    // marker path looking towards `look` (Archicad's third click), infinite depth. `tilt` tilts the
    // cut plane about the line; `base` is the height the line lies at (the tilt's pivot).
    bool createDrawing(const QString& kind, const QVector<QPointF>& path, const QVector<double>& bulges,
        QPointF look, double tilt = 0.0, double base = 0.0);
    bool createSectionFromCutPlane(int plane);
    DrawingsPanel* drawingsPanel() const { return m_drawingsPanel; }
    QString drawingGuid(const QString& name); // "" if there is none
    // Open (or show) a drawing's tab and generate it in the background if it is out of date.
    bool openDrawing(const QString& guid);
    DrawingView* drawingView(const QString& guid) const { return m_drawingViews.value(guid); }
    void regenerateDrawing(const QString& guid);
    void showModelTab();
    // D71: the docking layout; the key of the current center view ("3d", "plan:<guid>", a drawing
    // guid or "sheet:<number>").
    DockLayout* dockLayout() const { return m_dock; }
    QMenu* buildViewContextMenu(); // for the current selection (empty: the view's commands)
    void showCommandSearch();
    void runCommand(QAction* action); // as if the user started it (named undo step, repeatable)
    UndoHistoryPanel* undoHistoryPanel() const { return m_undoPanel; }
    void jumpInHistory(int steps); // < 0 undo, > 0 redo, several steps at once
    QAction* lastCommand() const { return m_lastCommand; }
    void nudgeSelection(int dx, int dy, bool coarse);
    bool openDroppedFiles(const QStringList& paths);
    bool printSheet(const QString& number, QPrinter* printer);
    void printSheetDialog();
    bool orthoLocked() const { return m_orthoLock; }
    // Click points instead of typing them (QolTools.cpp): `done` gets the points and the wall under
    // the last one. pickPointAt/pickPointMoved are what the view's clicks call (and tests).
    void pickPoints(int count, bool rectangle, const QStringList& hints,
        std::function<void(const QVector<QPointF>&, const QString&)> done, bool repeat = false);
    bool pickingPoints() const { return bool(m_pick); }
    void pickPointAt(QPointF p, double tolerance = 0.05, Qt::KeyboardModifiers mods = {});
    void pickPointMoved(QPointF p, double tolerance, Qt::KeyboardModifiers mods);
    void cancelPick();
    void finishPick(); // an open-ended pick's Enter (needs its minimum of points)
    void setUserOrigin(QPointF origin); // typed absolute x, y measured from here (a project setting)
    void massingBoxCommand();   // height, then two corners
    void insertBlockCommand();  // the block, then where it goes
    void skylightCommand();     // the size, then its centre in the selected slab
    void pushPullCommand();     // click the face, then the distance
    bool pushPullFace(const QString& face, double distance);
    bool pushPullPicking() const { return m_pushPullPick; }
    void finishCommand(const QString& kind); // "floor", "skirting" or "wall", for the selected rooms
    void dwellingCommand(const QString& given = {}); // D433
    void shaftCommand();                     // two corners, then up to which level
    void mepCommand(const QString& kind);    // "duct", "pipe" or "cable_tray": a run of clicked points
    void placeMepTerminalCommand();          // D242: the kind, then where it goes
    void engineeringCalcDialog(const QString& kind); // D243-D247: "air", "water", "drainage", "panel", "structure"
    void beamSystemCommand();                // the type and spacing, then two corners
    void terrainHeightsDialog(const QVector<QPointF>& points); // clicked survey points: their heights
    void clipUnderlayCommand(bool clear); // a DXF/vector underlay clipped to a clicked rectangle (or not)
    bool setPhaseView(const QString& phase, const QString& filter); // D234: the phase the views show
    void assignPhaseDialog();             // D234: the selection's created/demolished phases
    bool editInstanceInPlace(bool on);    // D237: the selected placed model's edits go back to it
    bool saveModelToLibrary(const QString& folder = {}); // D237: default the office library folder
    bool loadModelFromLibrary(const QString& path = {});
    QString chooseModel(const QString& title);
    NodeGraphDialog* makeGraphDialog(const QString& script); // D238: the caller owns it
    void visualGraphDialog();
    QString currentViewKey() const;
    bool currentViewShowsCutSlider() const; // D91: false in plan tabs (no cut slider there)
    // A level's plan tab (D71): opened once, raised after; a view of the same model as the 3D tab.
    Viewport* openPlanTab(const QString& storey); // nullptr if it isn't a level of this model
    Viewport* modelView() const;                  // the 3D tab's view
    ToolPalette* toolPalette() const { return m_palette; } // D71: the tools on the left
    ToolOptionsBar* toolOptions() const { return m_toolOptions; } // the active tool's fields
    StatusStrip* statusStrip() const { return m_status; }          // the bottom bar
    // Sheets and project info (Slice 16, M4 exit).
    SheetsPanel* sheetsPanel() const { return m_sheetsPanel; }
    // Schedules and quantities (D77): the schedule window, opened on a scheme ("doors", "rooms", ...).
    SchedulesDialog* openSchedules(const QString& scheme = QString());
    SchedulesDialog* schedulesDialog() const { return m_schedules; }
    QString addSheet(const QString& paper, const QString& title); // its number, "" on failure
    bool placeOnSheet(const QString& number, const QString& drawingGuid, int scale = 100);
    void placeDrawingDialog(const QString& number); // choose the drawing and its scale in a modal
    void editSheet(const QString& number); // title, number, paper, background, placed drawings
    void editPlacedDrawing(const QString& number, const QString& drawingGuid); // title, scale, position
    bool placeLegend(const QString& number); // D74: a legend of the sheet's purpose, at a free spot
    bool placeSchedule(const QString& number); // a schedule table on the sheet
    bool placeSheetList(const QString& number, const QString& kind); // auto drawing/sheet list
    bool saveTitleBlockTemplate(const QString& number); // a reusable title block / master layout
    bool applyTitleBlockTemplate(const QString& number);
    bool openSheet(const QString& number);
    DrawingView* sheetView(const QString& number) const { return m_drawingViews.value(QStringLiteral("sheet:") + number); }
    bool exportSheet(const QString& number, const QString& path); // .pdf or .svg
    bool setProjectInfo(const QJsonObject& info);
    // D91: the sheet's title block, moved and its fields edited (saved with the sheet).
    QJsonObject titleBlock(const QString& number);
    bool setTitleBlock(const QString& number, const QJsonObject& changes);
    void editTitleBlock(const QString& number, QWidget* parent = nullptr);
    // How many elements the last generation sent to the serializer (-1: all, no visible pass).
    int lastDrawingVisibleCount() const { return m_lastDrawingVisible; }
    // Milliseconds the last drawing's visible-element pass spent on the GUI thread (before the worker).
    double lastDrawingIncludeMs() const { return m_lastIncludeMs; }
    // Everyday editing (Slice 17, Archicad's Edit menu). Copies are selected afterwards.
    bool copySelection(QPointF delta);          // a moved copy (Ctrl+drag)
    void copyToClipboard();                     // Ctrl+C
    bool paste();                               // Ctrl+V: onto the active level, same plan position
    bool duplicateSelection();                  // Ctrl+D
    bool mirrorSelection(QPointF a, QPointF b, bool copy); // Ctrl+M tool: two clicks; Ctrl copies
    bool multiplySelection(const QString& kind, const QJsonObject& params); // Ctrl+U: linear / polar
    bool offsetSelection(double distance);
    bool filletSelection(double size, const QString& mode); // D98: "fillet" or "chamfer"
    // D80: split, trim/extend (to a boundary or a corner), join/merge and unjoin walls and beams
    // (ModifyEdits.cpp). Ctrl (join = false) leaves the elements unjoined.
    ModifyTool* modifyTool() const { return m_modifyTool; }
    // D84: 2D drafting (DraftTools.cpp). The options bar gives the line type, the arc mode and a fill's
    // pattern, background pen and area label; the pen is the current pen.
    DraftTool* draftTool() const { return m_draftTool; }
    static bool isDraftTool(Tool tool);
    bool addDrafting(const QString& kind, const QVector<QPointF>& points, bool closed = false);
    // D393 (DrawingDraft.cpp): the 2D tools on a section or elevation; points in its view coordinates.
    bool addViewAnnotation(const QString& drawing, const QString& kind, const QVector<QPointF>& points,
        const QString& text = {}, const QJsonObject& options = {});
    // D392: an area with its tag from an outline (or one point inside walls); a line that bounds rooms.
    bool addArea(const QVector<QPointF>& points);
    bool addRoomSeparator(const QVector<QPointF>& points);
    bool fillAt(QPointF p); // Alt+click with the Fill tool: fill the closed shape around p
    bool fillFromShape();   // D165: magic wand on the selected closed shape
    QJsonObject draftOptions(const QString& kind) const;
    // Stretch tool on a drafting shape (D84 grips): a click near one of its points picks it up, the
    // next click puts it down. False when nothing was near (the wall stretch goes on).
    // The Stretch tool on outlines (drafting shapes, D84; slabs, D98, Archicad's pet palette): a click on a
    // point picks it up and the next puts it down; Ctrl+click on a point deletes it; a click on the middle
    // of an edge adds a point there and picks it up.
    bool draftGripClick(QPointF p, double tolerance, bool ortho, bool remove = false, bool curve = false);
    bool draftGripActive() const { return m_gripIndex >= 0; }
    // D87: the annotation pack (MarkupTools.cpp). Tag: click an element (with the leader on, then where
    // the text goes); north arrow, scale bar, revision cloud (drawn like a fill), angle (vertex, a point
    // on each side, the arc), radius/diameter (centre, a point on the circle, the text), level (a
    // point) or spot elevation (the point, the text). Tag all: the active level's untagged doors,
    // windows and walls that the view shows.
    static bool isMarkupTool(Tool tool);
    bool addTag(const QString& elementGuid, std::optional<QPointF> at = std::nullopt);
    bool addSymbol(const QString& kind, const QVector<QPointF>& points, const QString& text = QString());
    bool addCloud(const QVector<QPointF>& points);
    int tagAll();
    bool placeSheetSymbol(const QString& number, const QString& kind);
    bool placeSheetImage(const QString& number, const QString& path); // D98
    bool placeFigure(const QString& path, double widthMetres, QPointF bottomLeft); // D98: File > Place picture
    bool splitElement(const QString& guid, QPointF at, bool join = true);
    bool trimElement(const QString& guid, QPointF keep, const QString& boundary, QPointF b1, QPointF b2, bool join = true);
    bool cornerElements(const QString& first, QPointF p1, const QString& second, QPointF p2, bool join = true);
    bool joinElements(const QString& first, const QString& second);
    bool unjoinElements(const QString& first, const QString& second);
    // Drag to move (owner feedback): preview while dragging, move on release (Ctrl detaches).
    void dragMoveTo(QPointF start, QPointF current, double tolerance, Qt::KeyboardModifiers modifiers);
    bool dragFinished(QPointF start, QPointF current, double tolerance, Qt::KeyboardModifiers modifiers);
    // Milliseconds spent per step of editing (accumulated; for the tool benchmark).
    const QHash<QString, double>& timings() const { return m_timings; }
    void resetTimings() { m_timings.clear(); }
    bool columnAt(QPointF p, bool turned = false);
    // Slice 18: a room (Archicad zone) filling the walls around p; name asked unless quiet.
    bool roomAt(QPointF p, const QString& name = QString());
    // Slice 19: a roof over an outline (the roof kind and pitch from the toolbar); walls trimmed to it.
    bool createRoof(const QVector<QPointF>& outline);
    bool trimWallsToRoof(const QStringList& selection);
    bool releaseWallsFromRoof(const QStringList& selection);
    void setRoofKind(const QString& kind, double pitch);
    bool createSegment(QPointF p1, QPointF p2); // beam or grid axis, per the active tool
    int gridLineCount() const;
    void setWallToolActive(bool on) { setTool(on ? Tool::Wall : Tool::None); }
    bool createWall(const WallSegment& segment);
    bool createSlab(const QVector<QPointF>& outline);
    bool createDetail(const QVector<QPointF>& outline); // D116
    bool slabFromWalls(const QStringList& walls);
    // D109: slab edges (IfcMember) and a slope (rise over run) on the selected slabs.
    bool addSlabEdges();
    void slabSlopeDialog();
    bool insertOpening(const Host& host);
    bool treeHasGuid(const QString& guid) const;
    // Re-mesh changed elements and drop removed ones after an edit/undo/redo ({changed, removed}).
    void applyGeometry(const QJsonObject& geometry);
    // D78: selection tools (SelectionTools.cpp). Select similar: "type" = the selected elements' IFC
    // types (untyped: same class and predefined type), "class" = their classes. Find & Select runs a
    // query (kimbim.queries) and changes the selection by `how`: "replace", "add" or "remove"; it
    // returns how many elements matched (-1 if refused). Only what can be selected is taken: not on
    // hidden or locked layers, not hidden in the view. Criteria and selection sets are project settings.
    bool selectSimilar(const QString& mode);
    void selectAll(); // D92: with a creation tool active, its elements; otherwise everything
    static QString toolElementClass(Tool tool); // the IFC class a creation tool makes ("" if none)
    int findAndSelect(const QJsonObject& query, const QString& how = QStringLiteral("replace"));
    bool saveSelectionCriteria(const QString& name, const QJsonObject& criteria);
    bool deleteSelectionCriteria(const QString& name);
    bool saveSelectionSet(const QString& name);
    bool recallSelectionSet(const QString& name, const QString& how = QStringLiteral("replace"));
    bool deleteSelectionSet(const QString& name);
    FindSelectPanel* findSelectPanel(); // created and docked on first use
    // D86: the object library (LibraryTools.cpp). The Library panel (docked on first use) picks the
    // object; the Object tool places it on the active level where you click, turned by the object
    // angle (Tab: +90 degrees, a typed number: that angle; Shift+click: +90 for that click). One undo
    // step per object; the status for new elements and the active layer.
    LibraryPanel* libraryPanel();
    // The object with these unsaved values (D100: "Custom"; none: its Default), and start the tool.
    bool chooseObject(const QString& id, const QJsonObject& params = {});
    bool placeObjectAt(QPointF p, bool turned = false);
    // D100: what a click places: each object's current version, the last one used in this project
    // (object_versions' "last"), shown in the Library panel, the Version dropdown of the tool options
    // and the quick switcher (a right click while placing). currentObjectVersion: the current
    // object's saved (or office) version id, "" for its Default or Custom values. setObjectVersion
    // makes `key` the current object with that version (or, with `customValues`, Custom) and
    // remembers it as the last used; it does not start the tool.
    QString currentObjectVersion() const { return m_objectCustom ? QString() : m_objectVersion; }
    void setObjectVersion(const QString& key, const QString& versionId, const QJsonObject& customValues = {});
    void fillObjectVersionMenu(QMenu* menu); // Default, Custom, the project's, the office's, Settings...
    // The Object settings dialog for placing `key` (its current version selected); Place starts the
    // Object tool with what the dialog shows. False if cancelled.
    bool objectSettingsDialog(const QString& key);
    // D100: Edit... (Properties): the dialog in edit mode on the selection's type (one library type).
    // Apply moves the selection to the version picked in the list, or applies the values: directly
    // when only the selection uses the type, else after asking whether to modify every object of the
    // type or create a new type (named) for the selection. Default moves the selection to the unnamed
    // type of the object's default values (a saved version it leaves stays as it is). One undo step;
    // the last version used (what a click places) stays. False if nothing changed.
    bool editObjectSettings();
    // That question's text: how many objects use the type, and how many of them are selected.
    static QString editSharedTypeText(int uses, int selected);
    // D101: the Object Editor (ObjectEditorDialog) on `source` ("new", a library id, "office:<id>",
    // "project:<id>" or "type:<GlobalId>"), modal. On a save: the Library panel's listing and thumbnails,
    // the object versions and the Object tool's form follow; an office save that left placed objects
    // outdated offers to update them. False if cancelled.
    bool openObjectEditor(const QString& source);
    // Customise a copy (Properties, Model menu): the editor on the selection's type. False without one.
    bool customiseObjectCopy();
    // "N placed objects use an older version of this object. Update them now?" for these placements (an
    // office save's outdated ones); yes updates just them from the library, one undo step. Quiet mode: the
    // answer setUpdateAnswerForTests gave (none: no).
    void offerLibraryUpdate(const QStringList& guids);
    void setUpdateAnswerForTests(bool yes) { m_updateAnswer = yes; }
    // Quiet mode: the answer that question gets ("all", "new" with `name`, or "" to cancel).
    void setEditChoiceForTests(const QString& mode, const QString& name = {})
    {
        m_editChoice = mode;
        m_editChoiceName = name;
    }
    struct ObjectFit {
        QPointF origin; // the object's left front corner
        double angle = 0.0; // degrees
    };
    // D97: where an object dropped at `p` stands against the nearest wall face (Fit to walls), if any.
    std::optional<ObjectFit> fitObjectToWall(QPointF p, double width, double depth) const;
    double objectAngle() const { return m_objectAngle; } // degrees
    void setObjectAngle(double degrees);
    void applyLibraryPaths(); // the office library from the preferences (folder and IFC files)
    // D81: checks (Checks.cpp). Runs kimbim.checks ("schema", "ids", "clash", "model") one by one on a
    // worker thread behind a progress dialog (Cancel stops them) and lists the issues in the panel;
    // false if any could not run or it was cancelled. IDS files (their XML) and clash sets are
    // project settings. showIssue selects the issue's elements and fits the view to them.
    ChecksPanel* checksPanel(); // created and docked on first use (Model > Check model...)
    bool runChecks(const QStringList& checks, const QJsonObject& options = {});
    bool addIdsFile(const QString& path);
    bool linkIdsFile(const QString& path); // D92: keep the IDS as a path into a folder, not embedded
    bool removeIdsFile(const QString& name);
    bool exportIdsReport(const QString& path);
    bool saveClashSet(const QString& name, const QJsonObject& set, const QString& replaces = QString());
    bool deleteClashSet(const QString& name);
    // D415: the building generator (Generator.cpp)
    void generateBuildingDialog();
    bool createBuilding(const QJsonObject& brief, int option);
    // D414: an IFC file comes back from another program: its changes, then the chosen ones (Exchange.cpp)
    QJsonObject reviewReturned(const QString& path, const QString& sent = QString());
    bool reviewReturnedFile(const QString& path); // with the dialog
    bool applyReturned(const QJsonArray& ids);
    void rememberSentFile(const QString& path); // the last whole export: what a returned file is compared with
    // D413: project rules (rules.py), and the check of what an edit touched, a moment after it.
    bool editRules(const char* fn, const QStringList& args); // "save_rule", "change_rules", "import_rules"
    void checkLive();                                       // now, without the wait
    int liveIssueCount() const { return int(m_liveIssues.size()); }
    void showIssue(const QStringList& guids);
    // M6: the pre-commit check results recorded with a version, in a dialog.
    void showVersionChecks(const QString& rev);
    // M2: the type manager and the classifications dialog (these edit the open model).
    void openTypeManager();
    void openClassifications();
    // D82: the Python console (ConsoleTools.cpp). Runs code / a .py file in kimbim.console's namespace on a
    // worker thread (Stop interrupts it), shows the output in the panel, then applies its edits (afterEdit)
    // and selection. Returns console_run's result: {ok, output, error, traceback, geometry, edited, select}.
    ConsolePanel* consolePanel(); // created and docked on first use
    QJsonObject runConsole(const QString& code);
    QJsonObject runConsoleFile(const QString& path);
    bool save();                        // to the current file; asks for a path if there is none
    bool saveAs(const QString& path);

signals:
    void firstChunkShown();
    void loadFinished(int elements, bool stopped);
    void loadFailed(const QString& error);

protected:
    void closeEvent(QCloseEvent* event) override;
    void dragEnterEvent(QDragEnterEvent* event) override;
    void dropEvent(QDropEvent* event) override;
    void resizeEvent(QResizeEvent* event) override;
    bool nativeEvent(const QByteArray& eventType, void* message, qintptr* result) override;

private:
    void buildMenus();
    void buildDocks();
    // A corrupt saved layout/geometry can ask for a multi-gigabyte window; reset it after show.
    void clampWindowSize();
    void applyDrawingPrefs(); // the drawing timeout and hidden-line mode, from the preferences
    void applyViewPreferences(); // D92: the perspective field of view and the home view, from the preferences
    void refreshNorthArrow(); // D92: the plan north indicator, from true north and the preference
    void applyTitleBarPreferences(); // D92: which controls the title bar holds
    void applyToolbarPreferences();   // D135: which toolbars the user hid
    void showAbout();
    void openDialog();
    void stopLoading();
    // "Working on it": a modal while a model loads, so an open that takes a while (and input that
    // would wait on the meshing worker) never looks like a dead window.
    void showLoadProgress(const QString& text);
    void updateLoadProgress(const QString& text);
    void closeLoadProgress();
    void showError(const QString& title, const QString& message);
    void refreshProperties();
    void afterEdit(const QJsonObject& result = {});
    bool maybeSave();
    QJsonObject bridge(const char* fn, const QStringList& args = {});
    // The same call on a worker thread, behind a progress dialog (slow work such as making a .nic).
    QJsonObject bridgeInBackground(const char* fn, const QStringList& args, const QString& label);
    void saveAsDialog();
    void addPropertyDialog(const QString& pset);
    void addPropertySetDialog();
    void typeEditDialog(const QString& pset, const QString& prop);
    void refreshLevels();
    void addLevelDialog();
    void levelsDialog(); // D79: Model > Levels..., the levels table
    void materialsDialog(MaterialsEdits::Kind kind); // D96: Graphics > Building materials / Surfaces / Composites
    void materialsCommand(const char* command, const QString& done);
    bool setElementMaterial(const QString& kind, const QString& name); // D96: the Properties panel's Material row
    QString wallReference() const;
    void refreshConstructionGrid(); // D98
    void gridOptionsDialog();
    void gridSystemDialog(); // D98: Model > Grid system...
    void updateFromLibrary(bool all = false); // D99: selection (or every library object) from the library
    bool flipWalls(const QStringList& guids); // D97: Model > Flip walls
    void curveWallCommand();                 // W16.5: straight wall to curved by radius
    void straightenWallCommand();            // W16.5: curved wall back to straight
    bool setJunctions(const QString& mode);    // D97: through, butt or materials, for the selection
    void setPlanView(bool plan);
    void buildModelingToolbar();
    void buildPalette();
    void newSheetDialog(const QString& paper);
    void refreshTypes();
    void wallHeightDialog();
    void copyToLevelDialog();
    void buildVersions();
    void updateVersionsButton();
    void enableVersioningDialog();
    void refreshProject();
    void refreshLayers();
    void refreshLayerState();
    void refreshGraphics();
    void regenerateOpenDrawings();
    void editPurposePieces();
    void refreshAnnotations();
    void refreshModelLines(); // W12.4: 3D model lines in the viewport
    void annotationClick(QPointF p, Qt::KeyboardModifiers modifiers = {});
    void afterCopy(const QJsonObject& result);
    void multiplyDialog();
    void offsetDialog();
    void filletDialog();
    void refreshDrawings();
    void refreshSheets(bool changed = true); // changed: the model changed, sheets need composing again
    void georefDialog();
    void terrainDialog();
    void parcelsCommand(); // W7.1: closed property lines with bearings and area
    void sitePlanCommand(); // W7.4: a worksheet with contours, parcels and a north arrow
    void subregionsCommand(); // W7.2: named terrain regions with material and cut/fill
    void gradeToPointCommand(); // W7.3: flatten a circular terrain area to an elevation
    void gradeToLineCommand(); // W7.3: flatten a corridor along a line
    void slopeArrowCommand(); // W7.3: a downhill arrow with its slope
    void issuesDialog();
    void linkModelDialog();
    void linksDialog();
    void meshLinksDialog(); // D221: live Rhino/Grasshopper mesh exports
    void visualScriptsDialog(); // D223: linear visual scripts
    void analyticalModelDialog(); // D224: derived structural analytical model
    void aiVisualiserDialog(); // D225: sketch to image through an external model
    void rebuildLinkWatch();   // D140: keep the linked files watched for live edits
    void refreshLinksIfStale();
    void splitView();          // D153: another viewport beside the active one
    void alignDialog();        // D154: align the selection's edges or centres
    void ceilingDialog();      // D156: an IfcCovering ceiling over a slab or closed walls
    void wallOpeningDialog();  // D157: a bare hole through a wall
    void elevateDialog();      // D159: move the selection up or down
    void setSelectionLocked(bool locked); // D160: pin or unpin the selection
    void groupSelection(bool ungroup);   // D162: group or ungroup the selection
    void curtainWallDialog();
    void terrainPadDialog();
    void exportImageDialog();
    void importMeshDialog(QString path = {});      // a dropped file skips the file dialog
    void importPointCloudDialog(QString path = {});
    void attributesDialog();
    void fontsDialog(); // D419: project font files and roles
    void keynotesDialog();
    void projectInfoDialog();
    void roomScheduleDialog();
    void roomColorsCommand(); // W12.1: room fill scheme by name or number
    void keySchedulesCommand(); // W5.4: named keys assigning shared property values
    void areaBoundariesCommand(); // W12.2: area boundaries, tags and totals
    void areaPlanDialog(); // D182: gross and rentable areas
    void exportSheetDialog(bool pdf);
    void exportAllSheetsDialog();
    void publishSheetSetDialog(); // D172: publish a chosen set of sheets
    void exportDxfDialog(); // D83: File > Export DXF... (DxfExport.cpp)
    void addUnderlayActions(QMenu* file); // D85 (Underlays.cpp)
    void drawingClick(QPointF p, Qt::KeyboardModifiers modifiers);
    void onDrawingGenerated(const QString& guid, const QJsonObject& result, const QString& error);
    void activateView(const QString& key);
    void activateElement(const QString& guid); // double-click: properties, or a level's plan
    // QolTools.cpp: the view's right-click menu, command search, Repeat last command, Undo history,
    // nudging, snap/ortho toggles, dropped files and printing.
    void buildQolTools();
    void noteCommand(QAction* action); // the user started it: names its undo step, may be repeated
    void refreshUndoHistory();
    // Every model view gets the same signal handlers: `connect` runs for the views open now and
    // for every plan tab opened later.
    void onEachView(const std::function<void(Viewport*)>& connect);
    void closePlanTabs(const QStringList& keep = {});
    void closeView(const QString& key);
    void saveVersionDialog();
    LargeIfc askLargeIfc(const QString& path, double mb);
    void askImportStatus(); // D74: after an IFC opens, offer to mark the elements without a status
    bool askReadOnly(const QJsonObject& refused);
    bool prepareToOpen();
    void rememberRecent(const QString& path);
    void fillRecentMenu();
    void maybeAutoVersion();
    void afterSave();
    bool commitVersion(const QString& message);
    void saveAsFolderDialog();
    void exportIfcDialog();
    void reviewReturnedDialog(); // D414
    QString sentFileKey();
    void newProjectDialog();
    void saveAsTemplateDialog();
    void changeSchemaDialog();
    void projectSettingsDialog();
    void loadProjectSettings();
    void resetForNewModel();
    void preferencesDialog();
    void applyPreferences(); // save them and make the running window follow
    void restartRecoveryTimer();
    void saveLayerStates();
    void openProjectDialog();
    void startLiveSessionDialog();
    void joinLiveSessionDialog();
    void pushLiveChanges();
    void pullLiveChanges();
    void liveStatusDialog();
    void liveCheckpointDialog();
    void stopLiveSession();
    void newOptionDialog();
    void milestoneDialog();
    void newRevisionDialog(); // D171: a revision record sheets can carry
    void deleteOptionDialog();
    void combineDialog();
    void objectHistoryDialog();
    void beforeAfterDialog(const QString& guid, const QString& revA, const QString& revB);
    bool resolveUnsavedForSwitch();
    void openingSizeDialog();
    QJsonObject openingInfo(const QString& guid);
    void updateToolPreview();
    void setupModifyTools(ToolOptionsBar* bar); // D80
    void startModifyTool(Tool tool);
    void updateModifyPreview();
    void setupDraftTools(ToolOptionsBar* bar); // D84
    void setupLibrary(QMenu* model); // D86
    void updateObjectPreview();
    void refreshLibrary();
    void startDraftTool(Tool tool);
    void draftPointer(QPointF p, double tolerance, Qt::KeyboardModifiers mods, bool click);
    void updateDraftPreview();
    void setupStairTools(ToolOptionsBar* bar); // D88
    void startStairTool(Tool tool);
    bool stairPointer(QPointF p, double tolerance, Qt::KeyboardModifiers mods, bool click);
    void updateStairPreview();
    QJsonObject stairOptions() const;
    QJsonObject stairSymbolData(); // the level's stair symbols; refreshes the stair/part map
    void expandAssemblies(QStringList& guids) const;
    void setupMarkupTools(ToolOptionsBar* bar); // D87
    void setupInputAids();                      // D89 (MainWindowInputAids.cpp)
    bool trackerTool() const;                   // the current tool places points
    bool trackerClassic(const Tracker& tracker); // the tool's own typed value
    void startMarkupTool(Tool tool);
    void markupPointer(QPointF p, double tolerance, bool click);
    void updateMarkupPreview();
    bool modifyResult(const QJsonObject& r, const QString& failure);
    QJsonObject currentType() const;
    void refreshSnapData();
    void showSnap(const Snap& snap);
    void buildCutsToolbar();
    void applyCuts();
    struct CutSettings;
    void applyCutsTo(Viewport* view, CutSettings& settings);
    int addCutPlaneTo3D(const CutPlane& plane);
    void pushCutPlanesToPanel();
    enum class CutTool { None, Vertical, Oblique, Face };
    void startCutTool(CutTool tool);
    void endCutTool();
    void cutPlaneClick(const QPointF& p);
    void horizontalCutDialog();
    void cropRegionDialog(); // D134: crop the active view to an X/Y rectangle
    void clearCropRegion();
    void cropDrawingDialog(); // D190: crop the active drawing to a paper rectangle
    void annotationCropDialog(); // W5.7: crop only the drawing's annotations
    void scopeBoxesCommand(); // W5.5: named 3D boxes that scope views
    void viewFiltersCommand(); // W5.9: named filters that hide elements in a drawing
    void clearDrawingCrop();
    void viewRangeDialog(); // D136: the active view's top and bottom
    void clearViewRange();
    CutTool m_cutTool = CutTool::None;
    QVector<QPointF> m_cutPoints;
    QVector<CutPlane> m_cutDragBase;
    QMenu* m_cutPlanesMenu = nullptr;
    QString m_pendingSketchName;  // W16: the name chosen while waiting for a face
    bool m_sketchFacePick = false; // W16: the next picked face starts a sketch
    QString m_pendingWorkPlaneName; // W16: the name chosen while waiting for a work plane face
    bool m_workPlaneFacePick = false; // W16: the next picked face saves a named work plane
    QString m_pendingPaintMaterial; // W12.5: the material chosen while waiting for a face
    bool m_paintFacePick = false; // W12.5: the next picked face is painted
    QString m_pendingSplitMaterialA; // W12.5: the two region materials while waiting for a face
    QString m_pendingSplitMaterialB;
    QString m_splitAxis; // W12.5: X, Y or Z
    bool m_splitFacePick = false; // W12.5: the next picked face is split
    QString m_pendingFaceBuildKind; // W16.4: wall, slab or roof while waiting for a face
    bool m_faceBuildPick = false; // W16.4: the next picked face becomes an element

    void applySelection(const QStringList& guids, const QString& how); // D78
    QStringList unselectableLayers() const;
    void refreshFindSelect();
    FindSelectPanel* m_findSelect = nullptr;
    LibraryPanel* m_library = nullptr;
    QAction* m_objectTurn = nullptr; // Tab while the Object tool is active
    double m_objectAngle = 0.0;
    std::optional<QPointF> m_objectHover;
    // D100: the current object's version: its id (or "" for the Default), or Custom values; the values
    // (sizes for the preview) and object_versions' reply for the current object.
    QString m_objectVersion;
    bool m_objectCustom = false;
    QJsonObject m_objectValues;
    QJsonObject m_objectVersions;
    QComboBox* m_objectVersionCombo = nullptr; // D100: the Object tool's Version dropdown
    void loadObjectVersion();   // the current object's last used (object_versions)
    void showObjectVersion();   // into the panel label and the Version dropdown
    void refreshObjectLabels(); // every listed object's current version in the panel
    // Both, and the current object's versions and last used again (undo, redo, Edit...: versions may
    // have come or gone); nothing without the Library panel.
    void refreshObjectVersions();
    // D101: the panel's listing again (project objects come and go with saves and undo; edited objects
    // redraw their thumbnails), then refreshObjectVersions. The office paths are not sent again.
    void refreshLibraryListing();
    QString objectVersionName(const QJsonObject& last, const QJsonArray& versions) const;
    QJsonObject versionEntry(const QString& id) const; // of the current object (an office copy too)
    bool m_libraryPathsSent = false;
    void refreshChecks(); // D81
    ChecksPanel* m_checks = nullptr;
    void buildConsoleActions();
    void runScriptDialog();
    QJsonObject runConsoleCall(const char* fn, const QString& arg);
    ConsolePanel* m_console = nullptr;
    QJsonObject assistantConfig(); // D102 phase 3: provider and context for the Assistant panel
    AssistantPanel* m_assistant = nullptr;
    StudioPanel* m_studio = nullptr;

    // D102 phase 2: the live agent session, the status indicator and the proposal review bar.
    void startAgentLive();
    bool ensureAgentLive(); // start it on demand (Review/Reject/Accept), with the reason on failure
    void stopAgentLive();
    void pollAgentLive();
    void pollLiveCollab();
    void applyLivePeers(const QJsonObject& live);
    bool m_liveColored = false; // the view has a live session's colours; other colours are not its to clear
    bool m_liveNoted = false; // the status bar has its message
    void applyAgentResult(const QJsonObject& result);
    // D390 (AgentAppSettings.cpp): shortcuts and preferences for the agent, each change confirmed by the user.
    QJsonObject agentAppRequest(const QString& tool, const QJsonObject& args);
    QJsonObject agentSetShortcuts(const QJsonArray& changes);
    QJsonObject agentSetPreferences(const QJsonObject& changes);
    bool confirmAgentChange(const QString& title, const QString& question, const QStringList& lines);
    void applyViewCommands(const QJsonArray& commands); // D240
    void reviewProposal(const QString& task);
    void acceptProposal(const QString& task, const QJsonObject& resolutions = {});
    void rejectProposal(const QString& task);
    void connectAgentDialog();
    ProposalBar* m_proposalBar = nullptr;
    QToolBar* m_proposalToolbar = nullptr;
    QFileSystemWatcher* m_linkWatcher = nullptr; // D140: changed linked IFCs refresh themselves
    QTimer* m_linkRefreshTimer = nullptr;
    QTimer* m_agentPoll = nullptr;
    QTimer* m_livePoll = nullptr;
    bool m_agentLive = false;
    int m_agentPollTicks = 0;
    std::function<bool(const QString&, const QStringList&)> m_agentConfirm; // tests answer the question

    void onOpened(const QJsonObject& info);
    void onChunk(const MeshChunk& chunk);
    void onFinished(int elements, bool stopped);
    void onFailed(const QString& error);
    void finishOpen(quint64 token); // the heavy panels, after the model has loaded
    void completeOpen(quint64 token);
    void startOpenTask(quint64 token, std::function<QJsonObject()> job,
        std::function<void(const QJsonObject&)> apply);
    void runBridgeAsync(std::function<QJsonObject()> job, std::function<void(const QJsonObject&)> apply,
        std::function<void()> done = {});
    void applyProjectState(const QJsonObject& state, const QJsonObject& history, const QJsonObject& doc);
    void applyGraphics(const QJsonObject& state);
    void applySnapData(const QJsonObject& data, quint64 token);
    void startSnapRequest(quint64 token, const QString& storey, const QString& mesh);

    bool m_quiet;
    QString m_importStatusAnswer;
    QString m_editChoice, m_editChoiceName; // D100: setEditChoiceForTests
    bool m_updateAnswer = false; // D101: setUpdateAnswerForTests
    bool m_askImportStatus = false; // an IFC is loading: ask about unmarked elements when it's done
    std::function<LargeIfc(const QString&, double)> m_largeIfcAnswer;
    Preferences m_prefs; // D72: user preferences (in memory only in quiet mode)
    bool m_loading = false;
    QProgressDialog* m_loadProgress = nullptr; // the modal that says the model is loading
    bool m_needsOpenRefresh = false;
    quint64 m_openToken = 0;
    int m_openPending = 0;
    int m_openElements = 0;
    quint64 m_snapToken = 0;
    quint64 m_snapWanted = 0;
    bool m_snapPending = false;
    int m_loadedElements = 0;
    QString m_path;
    QElapsedTimer m_loadTimer;
    Scene* m_scene;
    Viewport* m_viewport; // the active model view (3D or a plan tab)
    ModelTreePanel* m_tree;
    PropertiesPanel* m_properties;
    QThread m_thread;
    ModelLoader* m_loader;
    QStringList m_selection;
    UndoHistoryPanel* m_undoPanel = nullptr;
    QPointer<QAction> m_lastCommand;
    // D413: the check while drawing (Checks.cpp)
    void noteLiveEdit(const QJsonObject& geometry);
    void showLiveIssues();
    void updateLiveIssues(const QString& newest);
    QTimer* m_liveTimer = nullptr;
    QSet<QString> m_liveChanged, m_liveRemoved;
    QJsonArray m_liveIssues;
    double m_liveSeconds = 0;
    bool m_liveShown = false; // the panel's results are these
    // D412: the cost estimate (CostEstimate.cpp)
    void editCost(const char* fn, const QString& argument);
    void refreshCost(bool now = false);
    CostPanel* m_cost = nullptr;
    double m_costSeconds = 0;
    // D411: the construction schedule (ConstructionSequence.cpp)
    QJsonObject editConstruction(const char* fn, const QStringList& args);
    void refreshConstruction();
    bool loadConstructionTimeline();
    void applyConstruction();
    void constructionTick();
    void generateConstructionDialog();
    void constructionCalendarDialog();
    void constructionVideoDialog();
    ConstructionPanel* m_construction = nullptr;
    QTimer* m_constructionTimer = nullptr;
    QElapsedTimer m_constructionClock;
    QDate m_constructionDate, m_constructionPlayFrom, m_constructionStart, m_constructionFinish;
    double m_constructionSpeed = 0;
    QVector<QPair<QDate, QHash<QString, QString>>> m_constructionSteps; // what changes on each date
    int m_constructionApplied = -1;
    QHash<QString, QString> m_constructionState; // GlobalId -> its state on the day shown
    QSet<QString> m_layerHiddenNow, m_layerLockedNow; // without the simulation
    QPointer<QDialog> m_walkthroughDialog; // D249: the one modeless Walkthrough dialog
    QAction* m_repeatLast = nullptr;
    QAction* m_objectSnaps = nullptr;
    QAction* m_orthoAction = nullptr;
    void quantitySheetsCommand(); // D395
    void showDiagram(const QString& quantity); // D396: N, Vz, My, Mz, deflection; empty: none
    QActionGroup* m_diagramActions = nullptr;
    QPointer<Viewport> m_diagramView;
    void mepSpaceCommand(); // D394
    void sprinklerCommand();
    void flexRunCommand();
    QJsonObject m_mepInputs; // the last values typed in the MEP dialogs of this session
    QString m_pendingLabel; // the command being run: its undo step's name
    QTimer* m_pendingTimer = nullptr; // drops the label once the command (and its dialog) is done
    int m_seenStepId = 0;   // the newest undo step already named
    bool m_orthoLock = false;
    std::shared_ptr<PointPick> m_pick; // a command waiting for clicked points
    bool m_pushPullPick = false;       // push/pull waiting for a face
    void connectPickSignals();
    void groupModelMenu(); // the Model menu's commands in submenus
    void buildPhaseMenu(); // D234: View > Phases
    QSet<QString> phaseHidden(); // D234: elements the phase filter hides (and colours the demolished)
    QStringList m_phaseDemolished;
    bool m_phaseColoured = false;
    void buildFinishAndMepCommands();
    // D248: the Engineering menu (Engineering.cpp)
    void buildEngineeringMenu();
    void mepSystemsDialog();
    void drainRunCommand();
    void circuitFromSelection();
    void engineeringSettingsDialog();
    QSlider* m_cutSlider = nullptr;
    QLabel* m_cutLabel = nullptr;
    void updateCutSliderRange();
    LevelsBar* m_levels = nullptr;
    WallTool* m_wallTool = nullptr;
    PolygonTool* m_polygonTool = nullptr;
    HostTool* m_hostTool = nullptr;
    TwoPointTool* m_twoPointTool = nullptr;
    RotateTool* m_rotateTool = nullptr;
    GripTool* m_gripTool = nullptr;
    MeasureController* m_measure = nullptr;
    QToolButton* m_measureCopy = nullptr;
    ModifyTool* m_modifyTool = nullptr;
    QComboBox* m_modifyMode = nullptr;
    DraftTool* m_draftTool = nullptr;
    QString m_gripGuid; // a drafting shape's point being moved by the Stretch tool
    int m_gripIndex = -1;
    QVector<QPointF> m_gripPoints;
    QComboBox* m_draftLineType = nullptr;
    QComboBox* m_draftArcMode = nullptr;
    QComboBox* m_draftPolyMode = nullptr; // D98: polyline or spline
    static bool isViewTool(Tool tool); // D393
    DrawingView* draftingView() const; // the drawing in the front tab, when it can be drawn on
    void setupDrawingDraft();
    void connectDrawingDraft(DrawingView* view);
    bool startViewTool(Tool tool);
    void showViewToolHint();
    void refreshViewSnaps(DrawingView* view);
    void viewToolPointer(DrawingView* view, QPointF p, double tolerance, Qt::KeyboardModifiers mods, bool click);
    void redrawView(DrawingView* view, const QString& key);
    // D401: trim, offset, tag, points and the finish of a wall, on a section or an elevation
    bool editView(const char* fn, const QStringList& args, const QString& failed); // reports a refusal
    void showMarkMenu(DrawingView* view, const QString& guid, QPoint global, int point);
    void startViewOffset(DrawingView* view, const QString& guid);
    void applyFillDialog(const QString& fill);
    QStringList buildingMaterialNames();
    std::optional<QLineF> m_viewBoundary; // Trim: what the lines are trimmed to
    QString m_viewOffset;                 // the element a copy is being made of
    QString m_fillMaterial;               // the last values of the Apply to wall dialog
    double m_fillThickness = 4.0;         // mm
    DraftTool* m_viewDraft = nullptr;
    QVector<QPointF> m_viewPoints; // a dimension's or leader's points so far
    QComboBox* m_areaScheme = nullptr; // D392
    QLineEdit* m_areaName = nullptr;
    QComboBox* m_draftPattern = nullptr;
    QSpinBox* m_draftBackground = nullptr; // 0: no background
    QToolButton* m_draftShowArea = nullptr;
    QSpinBox* m_draftOutline = nullptr; // D92: -1 the fill's pen, 0 none
    QComboBox* m_draftPatternScale = nullptr; // D92: paper or model
    bool m_gripRect = false; // D92: the gripped shape is a rectangle (stays rectangular when asked)
    bool m_gripSlab = false; // D98: the gripped outline is a slab's
    bool m_gripDrawing = false; // D110: the gripped outline is a section/elevation marker
    QVector<double> m_gripBulges; // D110: its arcs, one bulge per segment
    bool m_gripClosed = false; // D218: the gripped outline is closed (its last edge too)
    QComboBox* m_tagStyle = nullptr;   // D87: Automatic (by kind) or a tag style
    QComboBox* m_tagShape = nullptr;   // the style's, or none / circle / box / hexagon
    QToolButton* m_tagLeader = nullptr;
    QComboBox* m_markupMode = nullptr; // radius / diameter, level / spot
    QLineEdit* m_markupText = nullptr; // a revision cloud's revision
    QString m_tagElement;              // the element picked, waiting for the text's place (leader)
    std::optional<QPointF> m_markupHover;
    DraftTool* m_pathTool = nullptr;      // D88: a stair's walking line, a railing's path
    QComboBox* m_stairKind = nullptr;     // stair / ramp
    QComboBox* m_stairShape = nullptr;    // straight, L, U, sketch, spiral
    QCheckBox* m_stairWinder = nullptr;   // D208: L stairs with three winder steps
    QComboBox* m_stairTurn = nullptr;     // left / right
    QDoubleSpinBox* m_stairWidth = nullptr;
    QDoubleSpinBox* m_stairTread = nullptr;
    QDoubleSpinBox* m_stairRiser = nullptr;   // target riser
    QDoubleSpinBox* m_stairLanding = nullptr; // 0: the width
    QDoubleSpinBox* m_rampSlope = nullptr;    // percent
    QDoubleSpinBox* m_rampRise = nullptr;
    QComboBox* m_railingMode = nullptr;   // on a stair / by path
    QDoubleSpinBox* m_railingHeight = nullptr;
    QHash<QString, QString> m_assemblyOf;          // a stair's part or symbol -> the stair
    QHash<QString, QStringList> m_assemblyMembers; // stair -> its parts
    QHash<QString, QString> m_assemblyType;        // stair -> IfcStair / IfcRamp
    bool m_detach = false; // Ctrl held on the click that finished a move/rotate
    std::optional<QPointF> m_columnHover;
    Tool m_tool = Tool::None;
    QHash<int, QAction*> m_toolActions;
    QComboBox* m_types = nullptr;
    QDoubleSpinBox* m_wallHeight = nullptr;
    // D205: slanted, tapered and segmented columns and beams
    QDoubleSpinBox* m_memberLeanX = nullptr;
    QDoubleSpinBox* m_memberLeanY = nullptr;
    QDoubleSpinBox* m_memberTaper = nullptr;
    QDoubleSpinBox* m_memberTop2 = nullptr;
    QSpinBox* m_memberSegments = nullptr;
    QComboBox* m_wallReference = nullptr; // D97: the Wall tool's reference line location
    QDoubleSpinBox* m_slabSlopeX = nullptr; // D168: the Slab tool's slope (rise over run)
    QDoubleSpinBox* m_slabSlopeY = nullptr;
    QCheckBox* m_slabEdge = nullptr;        // D168: add an edge member to the new slab
    QAction* m_gridShow = nullptr; // D98: View > Construction grid
    QJsonObject m_pickedUp;         // D97: the picked-up settings (pick_up's reply)
    QAction* m_gridSnap = nullptr; // D98: View > Grid snap
    QCheckBox* m_objectGravity = nullptr; // D97: objects land on the slab under them
    QCheckBox* m_objectFit = nullptr;     // D97: objects stand against the wall they are dropped by
    QComboBox* m_wallGeometry = nullptr;  // D97: straight or curved walls
    QToolButton* m_favourites = nullptr;  // D97: Archicad's Favourites for the active tool
    // D98: Trace & Reference: the mode, and the traced plans by "storey|mode" (rebuilt after edits)
    QString m_traceMode;
    struct TraceEntry {
        std::shared_ptr<const UnderlayLines> lines;
        double units = 1.0;
        QString reference;
    };
    QHash<QString, TraceEntry> m_traceCache;
    QTimer* m_traceTimer = nullptr;
    bool traceUnderlay(const QString& storey, Underlay* u, std::shared_ptr<const UnderlayLines>* lines);
    QComboBox* m_roofKind = nullptr;
    QComboBox* m_sectionShape = nullptr; // D110: Line, Polyline or Curve for section/elevation markers
    QComboBox* m_drawingDepthMode = nullptr; // D173: Infinite, cut only or a limited depth
    QDoubleSpinBox* m_drawingDepth = nullptr;
    QSpinBox* m_detailScale = nullptr;   // D116: the detail view's 1:n
    bool m_sectionPathDone = false;      // D110: the path is closed; the next click is the look side
    QDoubleSpinBox* m_roofPitch = nullptr;
    bool m_warnedInconsistent = false;
    HistoryPanel* m_history = nullptr;
    LayersPanel* m_layersPanel = nullptr;
    QSet<QString> m_hiddenLayers, m_lockedLayers;
    QMenu* m_graphicsMenu = nullptr; // D73: the editors (Tasks 11-12 add to it)
    QString m_currentView;
    QHash<QString, QString> m_instanceOf; // element -> model instance it belongs to
    QHash<QString, QStringList> m_instanceMembers;
    QVector<QPointF> m_annotationPoints; // the dimension/section tool's clicks so far
    QVector<double> m_sectionBulges;     // D110: one bulge per segment of the marker being drawn
    QStringList m_clipboard;            // Ctrl+C
    QString m_clipboardSource;          // D193: the project the clipboard came from
    DockLayout* m_dock = nullptr;     // center views and side panels (D71)
    QHash<QString, ViewHost*> m_hosts; // model views by key: "3d", "plan:<guid>"
    QWidget* m_cutColumn = nullptr;    // the plan-cut slider, in the active model view
    QVector<std::function<void(Viewport*)>> m_viewConnectors;
    ToolPalette* m_palette = nullptr;
    QAction* m_customizeTools = nullptr; // D407
    QMenu* m_viewMenu = nullptr;
    QMenu* m_viewTemplatesMenu = nullptr; // D186: named layer/scale/purpose snapshots
    ToolOptionsBar* m_toolOptions = nullptr;
    StatusStrip* m_status = nullptr;
    // Each view has its own cuts (a plan tab is cut at its level; the 3D tab need not be).
    struct CutSettings {
        bool planCut = false;
        bool box = false;
        double height = 1.2;
        Bnd_Box bounds;
        Bnd_Box crop; // D134: crop region (X/Y only)
        double viewDepth = -1.0; // D136: keep everything above the level minus this depth (< 0: no limit)
        QVector<CutPlane> planes; // D95: user planes (the 3D view's; plan tabs keep them empty)
        int selectedPlane = -1;
    };
    QHash<Viewport*, CutSettings> m_cuts;
    DrawingsPanel* m_drawingsPanel = nullptr;
    SheetsPanel* m_sheetsPanel = nullptr;
    SchedulesDialog* m_schedules = nullptr;
    QHash<QString, DrawingView*> m_drawingViews;
    QSet<QString> m_generating, m_generateAgain;
    QList<QThread*> m_drawingThreads;
    int m_lastDrawingVisible = -1;
    double m_lastIncludeMs = 0;
    bool m_clamping = false; // guards against recursion while resetting a corrupt window size
    TitleBar* m_titleBar = nullptr;     // D75: the one row of chrome
    QMenuBar* m_menuBar = nullptr;      // in the title bar (QMainWindow::menuBar() would replace it)
    QMenu* m_helpMenu = nullptr;
    QMenu* m_versionsMenu = nullptr;    // D75: everything about versions, also behind the Versions button
    QToolButton* m_versionsButton = nullptr;
    QList<QAction*> m_projectActions;   // the Versions entries shown in versioned projects
    QList<QAction*> m_unversionedActions; // ...and the ones shown in unversioned projects
    QList<QAction*> m_optionActions;    // the design options, current one checked
    QActionGroup* m_optionGroup = nullptr;
    QAction* m_newOptionAction = nullptr;
    QString m_currentOption;
    QString m_compareA, m_compareB; // the versions being compared (empty when not comparing)
    bool m_versioned = false;
    QHash<QString, double> m_timings;
    QString m_projectFolder;
    QMenu* m_recentMenu = nullptr;
    int m_savesSinceVersion = 0; // D72: automatic versions every N saves...
    QElapsedTimer m_sinceVersion; // ...or N minutes
    QJsonObject m_document;
    bool m_panelsShrunk = false; // D92: the panels are at their smaller width
    QJsonObject m_settings;       // the project settings (D72)
    QTimer m_recoveryTimer;       // D72: the recovery copy
    QTimer* m_gitFetchTimer = nullptr; // R4: periodic fetch
    bool m_gitFetching = false;
    QSet<QString> m_policyNoted; // D399: the protected areas already named for this project
    QSet<QString> m_policyLocked; // the areas where this person's changes need approval
    bool m_policyWaiting = false;
    bool m_proxySet = false; // the app put the proxy in the environment
    QLineEdit* m_lengthInput = nullptr;
    InputAidsController* m_inputAids = nullptr; // D89
    QAction* m_undo = nullptr;
    QAction* m_redo = nullptr;
    QAction* m_planCut = nullptr;
    QAction* m_sectionBox = nullptr;
    CutPlanesPanel* m_cutPlanesPanel = nullptr;
    QDoubleSpinBox* m_cutHeight = nullptr;
    QWidget* m_planCutButton = nullptr; // D92: the title bar controls the preferences can hide
    QWidget* m_cutSeparator = nullptr;
    QMenu* m_fileMenu = nullptr;
    // D85: underlays (Underlays.cpp): linework by file, page images by file/page/dpi/colour.
    QHash<QString, std::shared_ptr<const UnderlayLines>> m_underlayLines;
    QHash<QString, QImage> m_underlayImages;
    std::shared_ptr<const UnderlaySnapIndex> m_underlaySnap;
    QString m_underlaySnapKey;
    std::shared_ptr<UnderlayPicker> m_underlayPicker;
};

} // namespace kimbim
