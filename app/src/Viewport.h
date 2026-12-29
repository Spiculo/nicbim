// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QPointer>
#include <QImage>

#include <AIS_AnimationCamera.hxx>
#include <AIS_InteractiveContext.hxx>
#include <AIS_ViewCube.hxx>
#include <AIS_ViewController.hxx>
#include <OpenGl_Context.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <QColor>
#include <QHash>
#include <QPoint>
#include <QLineF>
#include <QPointF>
#include <QElapsedTimer>
#include <QSet>
#include <QVector>
#include <utility>
#include <optional>
#include <V3d_View.hxx>
#include <NCollection_Vec2.hxx>
#include <V3d_Viewer.hxx>
#include <gp_Ax2.hxx>
#include <gp_Pln.hxx>

#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QRect>
#include <QStringList>
#include <QWidget>

#include <array>
#include <functional>
#include <memory>
#include <vector>

#include <Image_PixMap.hxx>

class QShowEvent;

#include "ElementBatch.h"
#include "Scene.h"
#include "Underlay.h"

class QTimer;
#ifdef __APPLE__
class QOpenGLContext;
class QOffscreenSurface;
#endif
class QWheelEvent;

namespace kimbim {

// OCCT 3D view in a native Qt widget (D45). Navigation and click-selection come from
// AIS_ViewController; the model is a set of ElementBatch objects (D42) held by a Scene that several
// views can share (D71: the 3D tab and plan tabs).
class Viewport : public QWidget, protected AIS_ViewController {
    Q_OBJECT
public:
    explicit Viewport(QWidget* parent = nullptr);               // owns a new Scene (tests, self-test)
    explicit Viewport(Scene* scene, QWidget* parent = nullptr); // one view of `scene`
    ~Viewport() override;
    Scene* scene() const { return m_scene; }

    void addBatch(const Handle(ElementBatch)& batch);
    // Live edits (Slice 4): new geometry for these elements (old instances retired, selection kept),
    // or elements gone from the model.
    void replaceElements(const MeshChunk& chunk);
    void removeElements(const QStringList& guids);

    // Plan view (Slice 4): straight down on a level, no orbit. set3DView() returns to the 3D view.
    void setPlanView(double elevation);
    void setPlanRotation(double radians); // rotated-horizontal work plane (plan turns, geometry stays as drawn)
    double planRotation() const { return m_planRotation; }
    void set3DView();
    bool isPlanView() const { return m_planView; }
    // Preset views (D76, D91): the camera turns (~250 ms) to look from that side or corner and fits
    // the whole model, like Revit's cube. Not in plan views.
    void setStandardView(V3d_TypeOfOrientation orientation, bool animate = true);
    // Home view (D76, D92): south-east isometric by default; the user can set the current view as home
    // (a preference, applied to every viewport).
    void homeView(bool animate = true);
    static void setHomeView(const gp_Dir& dir, const gp_Dir& up);
    static gp_Dir homeDir();
    static gp_Dir homeUp();
    void useCurrentViewAsHome();           // capture this view's camera direction and up as home
    gp_Dir currentViewDirection() const;
    gp_Dir currentViewUp() const;
    static void setFieldOfView(double degrees); // the perspective camera's vertical field of view (D92)
    static double fieldOfView();
    // D92: how a box selects: by drag direction (AutoCAD), or Archicad's partial (any touch) / entire
    // (fully inside), whatever the direction.
    enum class BoxMode { Direction, Partial, Entire };
    static void setBoxMode(BoxMode mode);
    static BoxMode boxMode();
    static BoxMode boxModeFrom(const QString& preference); // "direction", "partial", "entire"
    // D155: marquee selection: a dragged rectangle always takes everything it touches, including
    // hidden elements (for 2D export and editing).
    static void setMarqueeSelection(bool on);
    static bool marqueeSelection();
    // Perspective camera (D76), per view; plan views stay orthographic (the setting comes back in 3D).
    void setPerspective(bool on);
    // D152: first-person walk/fly mode (WASD, Q/E, drag to look).
    void setWalkMode(bool on);
    bool isWalkMode() const { return m_walk; }
    bool isPerspective() const { return m_perspective; }
    // BCF viewpoints: restore a camera (eye, target, up) and projection.
    void setCamera(const gp_Pnt& eye, const gp_Pnt& center, const gp_Dir& up, bool perspective,
        double fov = 60.0, double scale = 1.0);
    bool isAnimating() const;
    void setAnimationDuration(double seconds) { m_animationSeconds = seconds; }
    // D92: the plan view's north indicator (a view option, on once true north is set). Display only;
    // shown only in plan views. `degrees` is counter-clockwise from the plan's +Y.
    void setNorthArrow(bool show, double degrees);
    bool northArrowShown() const { return m_planView && m_northWanted; }
    double northArrowAngle() const { return m_northDegrees; }
    // The view cube and its home button (D76), top right of 3D views; hidden in plan views.
    bool viewCubeShown() const { return !m_planView && !m_sketchView; }
    QRect viewCubeRect() const;   // widget pixels; clicks inside never reach selection
    QRect homeButtonRect() const;
    // The cube face, edge or corner under a widget point (false: none, or no window).
    bool viewCubeOrientationAt(const QPointF& pos, V3d_TypeOfOrientation* orientation);
    // Lines only (hidden-line drawing, Slice 4b): every batch, including later ones.
    void setLinesOnly(bool on);
    bool linesOnly() const { return m_scene->linesOnly; }
    void setWhiteModel(bool on); // D96: Archicad's white model 3D style
    bool whiteModel() const { return m_scene->whiteModel; }
    void setSketch(bool on); // D206: paper-and-pencil style
    bool sketch() const { return m_scene->sketch; }
    void setXray(bool on); // D206: see-through surfaces
    bool xray() const { return m_scene->xray; }
    void setShadows(bool on) { m_scene->setShadows(on); } // D96: sun shadows
    bool shadows() const { return m_scene->shadows(); }
    double planElevation() const { return m_planElevation; }
    // Screen point -> point on the horizontal plane z (metres). False without a window or when the
    // view ray is parallel to the plane.
    bool pointOnPlane(int x, int y, double z, gp_Pnt* out);
    // D219: screen point -> point on the work plane through m_workOrigin with the work normal.
    // A level, until the user tilts the plane.
    bool pointOnWorkPlane(int x, int y, gp_Pnt* out);
    // D219: the work plane's elevation at plan point (x, y); m_workZ when the plane is level.
    double workPlaneElevationAt(double x, double y) const;

    // Drawing mode (wall tool): left clicks and moves become points on the work plane (z, metres)
    // instead of selection; middle-button navigation keeps working. Esc/right click end drawing.
    void setDrawingMode(bool on, double workPlaneZ = 0.0);
    void setWorkPlaneZ(double z) { m_workZ = z; }
    // W16: a view aligned to a sketch plane; the pointer becomes plane coordinates and the 2D tools
    // draw on that plane.
    void setSketchPlane(const gp_Pnt& origin, const gp_Dir& x, const gp_Dir& y, const gp_Dir& normal);
    bool isSketchView() const { return m_sketchView; }
    // D219: the work plane's upward normal (0, 0, 1) is horizontal; tilt/bearing turn it.
    void setWorkPlaneNormal(const gp_Dir& normal) { m_workNormal = normal; }
    gp_Dir workPlaneNormal() const { return m_workNormal; }
    bool isDrawingMode() const { return m_drawingMode; }
    // D100: while drawing, a right click asks for a context menu (drawingContextRequested) instead of
    // ending (drawingEnded); Esc still ends. Off by default (the Object tool's quick switcher).
    void setRightClickMenu(bool on) { m_rightClickMenu = on; }
    bool rightClickMenu() const { return m_rightClickMenu; }
    // Rubber-band wall preview: a box along p1-p2 (plan metres); nullopt hides it.
    // `offset`: the body's centre to the left of the drawn line (D97: the reference line location).
    void setWallPreview(const std::optional<std::pair<QPointF, QPointF>>& axis, double thickness, double height,
        double offset = 0.0);
    // General tool preview: boxes along a-b, `width` across, from z0 to z1 (absolute metres).
    struct PreviewBox {
        QPointF a, b;
        double width = 0, z0 = 0, z1 = 0;
    };
    void setPreviewBoxes(const QVector<PreviewBox>& boxes);
    // D79: the active tool's own drawing in this view (the measure path); null removes it.
    void setToolOverlay(const Handle(AIS_InteractiveObject)& overlay);
    bool hasToolOverlay() const { return !m_toolOverlay.IsNull(); }
    void setDiagramOverlay(const Handle(AIS_InteractiveObject)& overlay); // D396: stays while tools work
    bool hasDiagramOverlay() const { return !m_diagramOverlay.IsNull(); }
    // The first element surface under a widget point, world metres (false: none, or no window).
    bool surfacePointAt(const QPointF& widgetPos, gp_Pnt* out);
    QPointF pointerPos() const { return m_pointer; } // the mouse's last position while drawing
    // D89: the input aids' drawings in this view (temporary guides in the plan, the tracker beside
    // the cursor); null removes one. Display only, over the model.
    enum class AidOverlay { Guides, Tracker };
    void setAidOverlay(AidOverlay which, const Handle(AIS_InteractiveObject)& overlay);
    bool hasAidOverlay(AidOverlay which) const { return m_aidOverlays.contains(int(which)); }
    // D89 Tab cycling (Revit): Tab with the mouse resting over overlapping elements highlights the
    // next one under the cursor (Shift+Tab the previous); a click there selects the highlighted one.
    QString cycleNext(const QPointF& widgetPos, bool backwards = false); // the highlighted guid ("" none)
    QStringList annotationGuidsAt(const QPointF& widgetPos); // D92: annotations under the cursor (for Tab)
    QString cycleCandidate() const { return m_cycleGuid; }
    QStringList elementsAt(const QPointF& widgetPos); // front to back (needs a window, or a provider)
    void setPickProvider(std::function<QStringList(const QPointF&)> provider) { m_pickProvider = std::move(provider); }
    // D89 touchpad: two-finger scroll pans (Shift: orbits in 3D), pinch and Ctrl+scroll zoom; with
    // "zoom" every wheel event zooms (mouse), with "pan" every un-modified scroll pans (touchpad),
    // "auto" tells them apart (pixel deltas, horizontal deltas or scroll phases mean a touchpad).
    enum class ScrollMode { Auto, Zoom, Pan };
    static void setScrollMode(ScrollMode mode);
    static ScrollMode scrollMode();
    static ScrollMode scrollModeFrom(const QString& preference); // "auto", "zoom", "pan", "precision"
    static void setNavigationPreset(const QString& preference); // D92: also the panning sensitivity
    static void setTabAnnotations(bool on);                     // D92: Tab cycling reaches annotations
    static bool tabAnnotations();
    enum class ScrollAction { None, Zoom, Pan, Orbit };
    ScrollAction lastScrollAction() const { return m_lastScroll; } // for tests
    void panByPixels(double dx, double dy);                  // the content follows (widget pixels)
    void zoomByFactor(double factor, const QPointF& widgetPos); // > 1 zooms in, keeping widgetPos still
    // Grid axes of the active level: dashed lines with their tags at both ends (not selectable).
    struct GridLine {
        QPointF a, b;
        QString tag;
    };
    void setGridLines(const QVector<GridLine>& lines, double z);
    // D98: Archicad's construction grid, drawn in plan tabs: main lines `spacing` apart with
    // `subdivisions` lighter ones between, turned `angle` radians about `origin`, at height `z`,
    // over the model's extent plus a margin. Hidden in 3D views; show = false removes it.
    struct ConstructionGrid {
        bool show = false;
        double spacing = 1.0;
        int subdivisions = 4;
        double angle = 0.0;
        QPointF origin;
        double z = 0.0;
    };
    void setConstructionGrid(const ConstructionGrid& grid);
    int constructionLineCount() const { return m_constructionLines; }
    // D85: underlays drawn in this view under the model (just above level `z`): DXF linework as one
    // OCCT segment array per underlay (vertex colours, placement as the object's transformation, so a
    // move or rotation re-uses the GPU buffers); PDF pages and images as a textured quad. Not
    // selectable. An underlay whose display settings are unchanged keeps its presentation.
    struct UnderlayView {
        Underlay underlay;
        std::shared_ptr<const UnderlayLines> lines; // DXF
        QImage image;                               // PDF page or image, already greyscaled/tinted
        double z = 0.0;
    };
    void setUnderlays(const QVector<UnderlayView>& underlays);
    int underlayCount() const { return int(m_underlays.size()); }
    qint64 underlaySegmentCount() const;
    // Plan annotations of the active level (Slice 13): text labels, dimensions, marks; drawn on
    // top, selectable (their guids join selectedGuids), hidden/locked with their layer.
    struct Annotation {
        QString guid, kind, text;
        QVector<QPointF> points; // world metres: text/mark anchor; dimension chain points + line point; leader tip..text
        double size = 2.5;       // text size in millimetres on paper (printed at 1:100)
        int pen = 0;             // D73: its pen; 0 = the annotations kind's pen
        // D84 drafting shapes (line, polyline, arc, circle, fill), drawn in plan views only: the
        // polylines to draw, the line type's dashes (mm on paper), and a fill's area, hatch,
        // solid or background pen and area label (text, at labelAt).
        QVector<QVector<QPointF>> curves;
        QVector<double> dash;
        QVector<QPointF> area;
        QVector<QLineF> hatch;
        bool solid = false;
        int backgroundPen = 0;
        int outlinePen = -1; // D92: a fill's outline pen (-1: the shape's own; 0: no outline)
        std::optional<QPointF> labelAt;
        bool isDrafting() const;
        // D87 symbols (tags, north arrows, scale bars, clouds, angle/radius/level dimensions), drawn in
        // plan views only: `curves` as above, filled polygons in the pen's colour, and text labels
        // (anchor: -1 start, 0 middle, 1 end).
        struct Label {
            QString text;
            QPointF at;
            double size = 2.5;
            int anchor = 0;
        };
        bool symbol = false;
        QVector<QVector<QPointF>> solids;
        QVector<Label> labels;
    };
    int draftingCount() const; // drafting shapes shown
    QVector<QPointF> annotationPoints(const QString& guid) const; // as listed (world metres)
    void setAnnotations(const QVector<Annotation>& annotations, double z, const gp_Trsf& plane = gp_Trsf());
    int annotationCount() const;
    void setModelLines(const QVector<QVector<gp_Pnt>>& lines); // W12.4
    int modelLineCount() const { return m_modelLineCount; }
    // Section and elevation markers (Slice 14): kind "section"/"elevation", text = the drawing's
    // name, points = the line's two ends and a point on the side it looks at. Shown in plan view on
    // every level (not in 3D, as in Archicad), selectable like annotations (Move, Rotate, Delete).
    void setDrawingMarkers(const QVector<Annotation>& markers, double z);
    int markerCount() const;
    QStringList annotationGuids() const;
    QStringList annotationTexts() const;
    // The cut planes' sections (owner feedback, D95): elements cut by a plane get the purpose's cut
    // fill and a bold outline (poché). `keepRegion` is every cut half-space (the sections are
    // clipped against them); `sectionPlanes` are the planes whose faces are drawn. Empty removes them.
    void setSectionHeight(std::optional<double> z);
    void setSectionPlanes(const std::vector<gp_Pln>& keepRegion, const std::vector<gp_Pln>& sectionPlanes);
    int sectionElementCount() const { return m_sectionElements; }
    int sectionPlaneCount() const { return m_sectionPlaneCount; }
    bool pocheSkipped() const { return m_pocheSkipped; } // very large model: clip cut, no cut fills
    int gridLineCount() const { return m_gridLineCount; }
    void clear();
    void fitAll();
    void fitModel(); // fit the model's elements, not the overlays (a plan's grid is unbounded)
    void fitTo(const QStringList& guids); // D81: zoom to these elements (keeps the direction)
    double zoomPercent() const; // 100 = the fitted view (D71: the bottom bar)

    int batchCount() const { return int(m_scene->batches.size()); }
    int elementCount() const { return m_scene->locate.size(); }
    QStringList guids() const; // in batch order
    QString typeOf(const QString& guid) const; // IFC class of a shown element ("" if unknown)
    // Compare (Slice 8): colour these elements (others keep their class colour) until cleared.
    void setElementColors(const QHash<QString, QColor>& colors);
    void clearElementColors() { setElementColors({}); }
    int coloredCount() const;
    // Layers (Slice 11): elements hidden or locked by their layer's state in the current view.
    void setLayerState(const QSet<QString>& hiddenGuids, const QSet<QString>& lockedGuids);
    bool isLocked(const QString& guid) const;
    int visibleElementCount() const;
    qint64 triangleCount() const;

    void selectGuids(const QStringList& guids);
    QStringList selectedGuids() const;
    // D73: the purpose's styles, visibility and pens, for every view of the scene (and its poché).
    void setGraphics(const Graphics& graphics, bool trueWeights);
    const Graphics& graphics() const { return m_scene->graphics; }
    bool isElementHidden(const QString& guid) const; // hidden for any reason (user, layer, visibility)
    void setHidden(const QStringList& guids, bool hidden);
    void isolate(const QStringList& guids);
    void showAll();
    void addClipPlanes(const std::vector<Handle(Graphic3d_ClipPlane)>& planes);
    void clearClipPlanes();
    int clipPlaneCount() const { return int(m_clipPlanes.size()); }
    int viewClipPlaneCount() const; // the cut planes on this view's V3d_View
    int clipPlaneLimit() const;     // the graphics driver's limit (0 when it cannot tell)
    // D95: the selected cut plane (translucent rectangle and normal handle); nullopt removes it.
    // Re-attach the OCCT window at the widget's current size (a hidden/resized tab can keep a native
    // window bigger than its widget, which draws over the toolbars and offsets clicks).
    void recreateWindow();
    void ensureWindowSize(); // re-attach the native window if it kept an old size
    void setCutPlaneOverlay(const std::optional<gp_Pln>& plane, double halfSize = 0);
    void clearCutPlaneOverlay() { setCutPlaneOverlay(std::nullopt); }
    bool hasCutPlaneOverlay() const { return !m_cutOverlay.IsNull(); }
    gp_Pln cutPlaneOverlay() const { return m_cutOverlayPlane; }
    bool cutPlaneHandleAt(const QPointF& widgetPos) const; // the drag handle under a point
    bool worldToWidget(const gp_Pnt& point, QPointF* out) const;
    // D95: from a face: the picked surface's triangle plane, kept side away from the camera.
    void setFacePickMode(bool on);
    bool facePlaneAt(const QPointF& widgetPos, gp_Pnt* point, gp_Dir* normal, QString* guid = nullptr);
    // Overlays belong to their view (D71); for tests.
    bool showsOverlay(const Handle(AIS_InteractiveObject)& obj, const Handle(V3d_View)& view) const;
    Handle(AIS_InteractiveObject) gridObject() const { return m_grid; }
    Bnd_Box boundsOf(const QStringList& guids) const; // all visible elements when empty
    QStringList elementsNear(const QStringList& guids, double gap) const; // D413: whose box is within `gap` (m) of theirs
    // The box of these elements' meshes (the building's), less the far outliers of a georeferenced
    // site: what a drawing frames. Void if none of them is shown.
    Bnd_Box buildingBounds(const QStringList& guids) const;

    // Measurement helpers used by --self-test.
    double measureFps(int frames);
    QString pickAt(int x, int y);
    // Renders the view into an image file through OCCT (independent of screen composition).
    bool dumpImage(const QString& path);
    // D102: the current camera rendered offscreen at exactly width x height pixels (the camera's
    // aspect follows the image), without the view cube. A null image without a window or on failure.
    QImage renderImage(int width, int height);
#ifdef __APPLE__
    /// macOS: a second V3d_View never renders (OCCT's neutral window keeps the first one's buffer),
    /// so a plan is rendered through the first view's window with its camera, clips and background.
    void renderThrough(const Handle(V3d_View)& target, int width, int height, Image_PixMap& out);
#endif
    // D147: a ray-traced render (materials, lights, shadows, reflections, AA); falls back to the
    // shaded render when the GPU cannot run it.
    QImage renderPhoto(int width, int height, int depth = 3, bool globalIllumination = false);
    // D257: the GPU raster profile used where OCCT's ray tracer cannot run (macOS: no bindless textures).
    QImage renderStudio(int width, int height);
    bool rayTracingAvailable() const;
    /// The OpenGL renderer string ("Apple M5"), for a render's metadata; empty when there is no context.
    QString glRenderer() const;
    bool projectCenterOf(const QString& guid, int* x, int* y) const;

    const Handle(AIS_InteractiveContext)& context() const { return m_context; }
    const Handle(V3d_View)& view() const { return m_view; }

    // Navigation (D48, Revit/ArchiCAD preset): middle-drag pans, Shift+middle-drag orbits around the
    // picked point, wheel zooms at the cursor, left-drag box-selects, right button is for menus.
    AIS_MouseGesture gestureFor(Aspect_VKeyMouse button, Aspect_VKeyFlags flags) const;
    Aspect_VKeyMouse pressedButtons() const { return PressedMouseButtons(); }
    AIS_MouseGesture activeGesture() const { return myMouseActiveGesture; }
    AIS_RotationMode rotationMode() const { return RotationMode(); }
    // Click/box selection modifiers: plain = replace, Ctrl = add (Revit), Shift = toggle (ArchiCAD).
    AIS_SelectionScheme selectionSchemeFor(Aspect_VKeyMouse button, Aspect_VKeyFlags flags) const;
    // Box selection in window pixels (what left-drag does); returns how many elements are selected.
    // Box selection: by default only elements you can see (not hidden behind others); `through`
    // also takes hidden ones (Alt while dragging, or the select-through setting).
    // D78: dragged right to left (x1 < x0) it is a crossing box (takes what it touches), left to right
    // a window box (only what is fully inside), as in AutoCAD and Revit.
    int selectInRectangle(int x0, int y0, int x1, int y1, AIS_SelectionScheme scheme, bool through = false);
    static bool isCrossingBox(int startX, int endX)
    {
        if (s_boxMode == BoxMode::Partial)
            return true;
        if (s_boxMode == BoxMode::Entire)
            return false;
        return endX < startX;
    }
    static BoxMode s_boxMode;
    static bool s_marquee;
    void setSelectThrough(bool on) { m_selectThrough = on; }
    bool selectThrough() const { return m_selectThrough; }
    // Guids with at least one visible pixel in the rectangle (nullopt: cannot tell, e.g. no window).
    std::optional<QSet<QString>> visibleIn(int x0, int y0, int x1, int y1);
    // Elements a section/elevation can see (Slice 14 visible-element pass, spike S6): an
    // orthographic camera on the line p1-p2 looking towards `look`, between heights z0 and z1,
    // up to `depth` metres beyond the line (< 0: no limit). Rendered offscreen in id colours.
    std::optional<QSet<QString>> visibleFrom(QPointF p1, QPointF p2, QPointF look, double z0, double z1, double depth);
    // Elements a floor plan can see (Slice 14 pass, for plan drawings): a top-down orthographic camera
    // over the model's `bounds` at `elevation`, cut `cut` metres above it, keeping what is below the
    // cut down to `floor` metres below the level. Rendered offscreen in id colours.
    std::optional<QSet<QString>> visibleFromPlan(const Bnd_Box& bounds, double elevation, double cut, double floor);
    // Mesh-based plan geometry for a drawing (no hidden-line pass): per element, its cut outline at
    // `cutZ` when it crosses that plane, else the outline of its top below it (projection). World x,y.
    // {cut: [{guid, loops}], proj: [{guid, loops}], bounds: [x0, y0, x1, y1]}.
    QJsonObject planGeometry(const QStringList& guids, double cutZ, double floorZ) const;
    // Mesh-based section/elevation geometry (OCCT polygon hidden-line removal, fast): the visible
    // edges of each element in the view plane and, for a section (`section` not null), the cut
    // outlines. View-plane metres (x right, y up), plus the view->world matrix for the SVG.
    // {proj: [{guid, lines: [x1,y1,x2,y2, ...]}], cut: [{guid, loops}], view: [16 numbers]}.
    QJsonObject viewGeometry(const QStringList& guids, const gp_Ax2& view, const gp_Pln* section, const Bnd_Box& bounds);
    // D110: a folded (bent or curved) section/elevation. Each strip is a straight camera segment;
    // its geometry is clipped to the segment's width and laid beside the previous ones, so the
    // drawing unfolds corner by corner. `section` false for an elevation.
    struct FoldStrip {
        gp_Ax2 view;
        gp_Pln cut;
        double width = 1.0;
        bool section = true;
    };
    QJsonObject viewGeometryFolded(const QStringList& guids, const QVector<FoldStrip>& strips, const Bnd_Box& bounds);
    QJsonObject finishViewGeometry(const gp_Ax3& ax3, const QJsonArray& proj, const gp_Pln* section) const;

signals:
    // D95: the selected plane's handle was dragged along its normal (live, metres since the press).
    void cutPlaneDragStarted();
    void cutPlaneDragged(double metres);
    void cutPlaneDragFinished();
    // From a face (D95): the clicked surface's point and normal.
    void facePicked(double x, double y, double z, double nx, double ny, double nz);
    // The same with the element that owns the face (W16: the host of a face sketch/opening).
    void facePickedOn(const QString& guid, double x, double y, double z, double nx, double ny, double nz);

    void selectionChanged(const QStringList& guids);
    // A frame finished painting: ends the "preparing the plan view" wait (a plan's cut fills are
    // built on the first paint, which can take seconds on a medium model).
    void painted();
    // Drawing mode. tolerance = ~10 screen pixels in metres at that point.
    void workPointMoved(QPointF point, double tolerance, Qt::KeyboardModifiers modifiers);
    void workPointClicked(QPointF point, double tolerance, Qt::KeyboardModifiers modifiers);
    void drawingEnded();      // Esc or right click: cancel / stop
    void drawingContextRequested(const QPoint& globalPos); // a right click with setRightClickMenu
    // A right click without a drag outside drawing mode: the element under the cursor ("" for none).
    void contextMenuRequested(const QPoint& globalPos, const QString& guid);
    // An arrow key outside drawing and walk mode: move the selection one step (coarse: Shift held).
    void nudgeRequested(int dx, int dy, bool coarse);
    void drawingConfirmed();  // Enter or double click: finish the current shape
    void lengthKeyTyped(const QString& text);
    // The mouse rested on an element ("" when it left it): the app shows a hint.
    void hovered(const QString& guid, const QPoint& globalPos);
    void zoomChanged(double percent);
    // Double-click on an element or a plan note (not while drawing): its properties (D71).
    void elementDoubleClicked(const QString& guid);
    // Drag to move (owner feedback): left-drag that starts on a selected element; points on the work
    // plane, tolerance = ~10 px in metres.
    void dragMoved(QPointF start, QPointF current, double tolerance, Qt::KeyboardModifiers modifiers);
    void dragReleased(QPointF start, QPointF current, double tolerance, Qt::KeyboardModifiers modifiers);

protected:
    QPaintEngine* paintEngine() const override { return nullptr; }
    void paintEvent(QPaintEvent*) override;
    void resizeEvent(QResizeEvent*) override;
    void showEvent(QShowEvent*) override;
    void mousePressEvent(QMouseEvent*) override;
    void mouseReleaseEvent(QMouseEvent*) override;
    void mouseMoveEvent(QMouseEvent*) override;
    void wheelEvent(QWheelEvent*) override;
    void keyPressEvent(QKeyEvent*) override;
    void keyReleaseEvent(QKeyEvent*) override;
    void mouseDoubleClickEvent(QMouseEvent*) override;
    bool event(QEvent*) override;                       // D89: native touchpad gestures
    bool focusNextPrevChild(bool) override { return false; } // D89: Tab is the view's (cycling, tracker)
    void leaveEvent(QEvent*) override;
    void OnSelectionChanged(const Handle(AIS_InteractiveContext)& ctx, const Handle(V3d_View)& view) override;
    void handleSelectionPoly(const Handle(AIS_InteractiveContext)& ctx, const Handle(V3d_View)& view) override;
    void handleViewRedraw(const Handle(AIS_InteractiveContext)& ctx, const Handle(V3d_View)& view) override;

private:
    bool ensureWindow();
    bool attachWindow(); // make a native window and give it to OCCT, replacing any previous one
#ifdef __APPLE__
    bool ensureOffscreen();  // macOS: an OCCT view backed by a Qt offscreen context
    void renderOffscreen();  // render one frame into m_frame (called from paintEvent)
#endif
    void applyNavigationPreset();
    void redisplay(const std::vector<int>& batches);
    bool retire(const QString& guid, std::vector<int>* touched); // true if it was selected
    NCollection_Vec2<int> toPixels(const QPointF& p) const;

#ifdef __APPLE__
    QOpenGLContext* m_gl = nullptr;              // the scene's GL context (shared)
    QOffscreenSurface* m_glSurface = nullptr;     // and its surface
    Handle(OpenGl_Context) m_offContext;          // this view's OCCT state over that context
    QImage m_frame;
#endif
    QPointer<Scene> m_scene;                  // shared with the other views of the model (a closed tab's view
                                              // can be deleted late: never touch a scene that is gone)
    Handle(AIS_InteractiveContext) m_context; // == m_scene->context()
    Handle(V3d_View) m_view;
    bool m_planView = false;
    bool m_sketchView = false;
    gp_Pnt m_sketchOrigin;
    gp_Dir m_sketchX{1.0, 0.0, 0.0};
    gp_Dir m_sketchY{0.0, 1.0, 0.0};
    gp_Dir m_sketchNormal{0.0, 0.0, 1.0};
    bool applyLayerState(const Handle(ElementBatch)& batch) const; // true if any element changed
    void applyDisplayMode(); // D96: every batch in the scene's display mode
    void applyColors(const Handle(ElementBatch)& batch) const;
    bool applyGraphics(const Handle(ElementBatch)& batch) const; // true if any element changed
    bool m_selectThrough = false;
    void keepOnlyVisible(const QSet<QString>& before, AIS_SelectionScheme scheme, int x0, int y0, int x1, int y1);
    // Renders the view's camera into a w x h offscreen image in id colours; guids seen in the rectangle.
    std::optional<QSet<QString>> idsInImage(int w, int h, int x0, int y0, int x1, int y1);
    // The id image from the current camera: every shown element in its id colour, nothing else (the
    // annotations, grid, cube, previews and underlays are left out). Rows from the top.
    struct IdImage {
        std::shared_ptr<Image_PixMap> image;
        std::array<int, 256> toLinear{};
        bool bgr = false;
        int width = 0, height = 0;
        int at(int x, int y) const; // the element id at a pixel (0: none); x right, y down
    };
    std::optional<IdImage> renderIds(int w, int h);
    QString guidOfId(int id) const; // empty if not a live element
    QSet<QString> selectedSet() const;
    void walkTick();
    void walkLook(double dx, double dy);
    bool m_walk = false;
    bool m_walkWasPerspective = false;
    QTimer* m_walkTimer = nullptr;
    QElapsedTimer m_walkClock;
    QSet<int> m_walkKeys;
    QPointF m_walkLookPos;
    bool m_walkLooking = false;
    bool m_drawingMode = false;
    bool m_rightClickMenu = false;
    bool m_rightPress = false;   // a right press outside drawing mode, waiting for its release
    QPointF m_rightPressPos;
    QTimer* m_hoverTimer = nullptr;
    bool m_dragCandidate = false;
    bool m_dragging = false;
    QPointF m_dragPressPos;
    QPointF m_dragStart;
    QPointF m_hoverPos;
    double m_workZ = 0.0;
    gp_Pnt m_workOrigin{0.0, 0.0, 0.0};
    gp_Dir m_workNormal{0.0, 0.0, 1.0}; // D219: the work plane's normal (a level plane by default)
    Handle(ElementBatch) m_preview;
    Handle(AIS_InteractiveObject) m_toolOverlay;
    Handle(AIS_InteractiveObject) m_diagramOverlay;
    Handle(AIS_InteractiveObject) m_cutOverlay;
    gp_Pln m_cutOverlayPlane;
    double m_cutOverlayHalfSize = 1.0;
    bool m_cutDragCandidate = false;
    bool m_cutDragging = false;
    QPointF m_cutDragPress;
    QPointF m_cutDragScreenDir;
    bool m_facePickMode = false;
    QPointF m_pointer;
    Handle(AIS_InteractiveObject) m_grid;
    Handle(AIS_InteractiveObject) m_construction; // D98
    ConstructionGrid m_constructionGrid;
    int m_constructionLines = 0;
    QRectF m_constructionExtent; // D98: the area the grid covers (world plan metres)
    void displayConstructionGrid();
    QVector<Annotation> m_annotationData;
    QVector<Annotation> m_markerData;
    double m_annotationZ = 0.0;
    gp_Trsf m_annotationPlane;
    QHash<QString, Handle(AIS_InteractiveObject)> m_annotations;
    Handle(AIS_InteractiveObject) m_modelLines; // W12.4
    int m_modelLineCount = 0;
    void displayAnnotations();
    std::vector<Handle(AIS_InteractiveObject)> m_sections;
    std::vector<gp_Pln> m_sectionKeep;
    std::vector<gp_Pln> m_sectionPlanes;
    int m_sectionElements = 0;
    int m_sectionPlaneCount = 0;
    bool m_pocheSkipped = false;
    void rebuildSections();
    void keepHere(const Handle(AIS_InteractiveObject)& obj);
    void keepOverlaysHere();
    int m_gridLineCount = 0;
    struct UnderlayShown {
        Handle(AIS_InteractiveObject) prs;
        QString key;
        qint64 segments = 0;
    };
    QHash<QString, UnderlayShown> m_underlays; // by underlay id (ViewportUnderlays.cpp)
    void removeUnderlays();
    bool workPoint(const QPointF& widgetPos, QPointF* point, double* tolerance);
    double m_planElevation = 0.0;
    double m_planRotation = 0.0; // radians: the rotated-horizontal work plane
    double m_fitScale = 0.0; // the view's scale when fitted (100%)
    bool m_needFit = false;  // a plan tab was fitted before it had a size; fit once it has one
    double m_lastZoom = -1.0;
    std::vector<Handle(Graphic3d_ClipPlane)> m_clipPlanes;
    // D76: view cube, preset views, perspective.
    void ensureViewCube();
    void eraseViewCube();
    // D92: the plan north compass.
    void ensureNorthArrow();
    void eraseNorthArrow();
    Handle(AIS_InteractiveObject) m_northArrow;
    double m_northDpr = 0.0;
    double m_northAngleShown = -1.0;
    bool m_northWanted = false;
    double m_northDegrees = 0.0;
    void applyProjection();
    void goTo(const gp_Dir& dir, const gp_Dir& up, bool animate, bool fit);
    void animateTo(const Handle(Graphic3d_Camera)& end, bool animate);
    void orbitBy(double dx, double dy); // dragging the cube: turntable around the view's target
    enum class CubePress { None, Cube, Home };
    Handle(AIS_ViewCube) m_cube;
    Handle(AIS_InteractiveObject) m_home;
    double m_cubeDpr = 0.0;
    Handle(AIS_AnimationCamera) m_animation;
    double m_animationSeconds = 0.25;
    bool m_perspective = false;
    // D89 (ViewportInput.cpp)
    QHash<int, Handle(AIS_InteractiveObject)> m_aidOverlays;
    QStringList m_cycleList;
    int m_cycleIndex = 0;
    QString m_cycleGuid;
    QPointF m_cyclePos;
    bool m_cycleClick = false; // the press selected the cycled element: swallow its release
    std::function<QStringList(const QPointF&)> m_pickProvider;
    ScrollAction m_lastScroll = ScrollAction::None;
    bool touchpadScroll(QWheelEvent* e);
    bool cycleClick(QMouseEvent* e);
    void highlightCycled();
    CubePress m_cubePress = CubePress::None;
    QPointF m_cubePressPos;
    bool m_cubeDragging = false;
};

} // namespace kimbim
