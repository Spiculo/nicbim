// SPDX-License-Identifier: GPL-3.0-or-later
#include "Viewport.h"
#include "CutPlaneOverlay.h"
#include "CutPlanes.h"
#include "Graphics.h"
#include "PolygonTool.h"
#include "ViewCube.h"

#include <AIS_RubberBand.hxx>
#include <Aspect_DisplayConnection.hxx>
#include <Graphic3d_ClipPlane.hxx>
#include <gp_Pln.hxx>
#include <OpenGl_GraphicDriver.hxx>
#include <Prs3d_Drawer.hxx>
#include <Standard_Failure.hxx>
#include <TCollection_ExtendedString.hxx>
#include <Graphic3d_AspectLine3d.hxx>
#include <Graphic3d_ArrayOfSegments.hxx>
#include <Graphic3d_AspectFillArea3d.hxx>
#include <Graphic3d_ArrayOfTriangles.hxx>
#include <Prs3d_TextAspect.hxx>
#include <Prs3d_Text.hxx>
#include <V3d_ImageDumpOptions.hxx>
#include <Image_PixMap.hxx>
#include <V3d_DirectionalLight.hxx>
#include <V3d_AmbientLight.hxx>
#include <Graphic3d_Camera.hxx>
#include <Graphic3d_RenderingParams.hxx>
#include <SelectMgr_EntityOwner.hxx>
#include <SelectMgr_Selection.hxx>
#include <Select3D_SensitivePoint.hxx>
#include <Select3D_SensitiveSegment.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>
#include <gp_Trsf.hxx>
#include <AIS_Shape.hxx>
#include <AIS_InteractiveObject.hxx>
#include <Aspect_SkydomeBackground.hxx>
#include <Graphic3d_CubeMap.hxx>
#include <Graphic3d_Group.hxx>
#include <Prs3d_Presentation.hxx>
#include <SelectMgr_Selection.hxx>
#include <BRep_Builder.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <TopoDS_Compound.hxx>
#ifdef _WIN32
#include <WNT_Window.hxx>
#elif defined(__APPLE__)
#include <Aspect_NeutralWindow.hxx>
#include <OpenGl_Context.hxx>
#include <Image_AlienPixMap.hxx>
#else
#include <Xw_Window.hxx>
#endif

#include <QElapsedTimer>
#include <QGuiApplication>
#include <QImage>
#include <QKeyEvent>
#include <QThread>
#include <QTimer>
#include <QMouseEvent>
#include <QWheelEvent>
#ifdef __APPLE__
#include <QOpenGLContext>
#include <QOffscreenSurface>
#include <QPainter>
#include <QSurfaceFormat>
#endif

#include <algorithm>
#include <array>
#include <cmath>
#include <QJsonArray>
#include <QJsonObject>
#include <HLRAlgo_Projector.hxx>
#include <HLRBRep_PolyAlgo.hxx>
#include <HLRBRep_PolyHLRToShape.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <BRepAdaptor_Curve.hxx>
#include <BRep_Tool.hxx>
#include <TopLoc_Location.hxx>
#include <GCPnts_QuasiUniformDeflection.hxx>
#include <gp_Ax3.hxx>
#include <gp_Vec.hxx>
#include <cmath>
#include <set>

namespace kimbim {

namespace {

// D92: the home view and the perspective field of view, shared by every view (user preferences).
gp_Dir g_homeDir = viewDirection(HomeOrientation);
gp_Dir g_homeUp = viewUp(HomeOrientation);
double g_fieldOfView = 45.0;

} // namespace

Viewport::BoxMode Viewport::s_boxMode = Viewport::BoxMode::Direction;
bool Viewport::s_marquee = false;

namespace {

Aspect_VKeyMouse toButtons(Qt::MouseButtons b)
{
    Aspect_VKeyMouse m = Aspect_VKeyMouse_NONE;
    if (b & Qt::LeftButton)
        m |= Aspect_VKeyMouse_LeftButton;
    if (b & Qt::MiddleButton)
        m |= Aspect_VKeyMouse_MiddleButton;
    if (b & Qt::RightButton)
        m |= Aspect_VKeyMouse_RightButton;
    return m;
}

Aspect_VKeyFlags toFlags(Qt::KeyboardModifiers mods)
{
    Aspect_VKeyFlags f = Aspect_VKeyFlags_NONE;
    if (mods & Qt::ShiftModifier)
        f |= Aspect_VKeyFlags_SHIFT;
    if (mods & Qt::ControlModifier)
        f |= Aspect_VKeyFlags_CTRL;
    if (mods & Qt::AltModifier)
        f |= Aspect_VKeyFlags_ALT;
    return f;
}

} // namespace


Viewport::Viewport(QWidget* parent)
    : Viewport(new Scene, parent)
{
    m_scene->setParent(this); // owned: this view is its only one
}

Viewport::Viewport(Scene* scene, QWidget* parent)
    : QWidget(parent)
    , m_scene(scene)
    , m_context(scene->context())
{
#ifndef __APPLE__
    // Windows/Linux: OCCT draws straight into the native window. On macOS the view is rendered
    // offscreen and painted by Qt, so QPainter needs the normal backing store.
    setAttribute(Qt::WA_PaintOnScreen);
    setAttribute(Qt::WA_NativeWindow);
#endif
    setAttribute(Qt::WA_NoSystemBackground);
    setMouseTracking(true);
    m_hoverTimer = new QTimer(this);
    m_hoverTimer->setSingleShot(true);
    m_hoverTimer->setInterval(450);
    connect(m_hoverTimer, &QTimer::timeout, this, [this] {
        if (m_drawingMode)
            return;
        Handle(ElementOwner) owner = Handle(ElementOwner)::DownCast(m_context->DetectedOwner());
        const QString guid = owner.IsNull() || !owner->batch() ? QString() : owner->batch()->guid(owner->index());
        emit hovered(guid, mapToGlobal(m_hoverPos.toPoint()));
    });
    setFocusPolicy(Qt::StrongFocus);
    setMinimumSize(200, 200);

    m_view = m_scene->createView();
    const Quantity_Color background(0.93, 0.94, 0.95, Quantity_TOC_RGB);
    m_view->SetBackgroundColor(background);
    ElementBatch::setBackground(background); // lines-only faces blend into it
    m_view->SetProj(HomeOrientation);
    m_animation = new AIS_AnimationCamera("kimbimViewAnimation", m_view);
    SetViewAnimation(m_animation); // played in handleViewRedraw, stopped by mouse input
    applyNavigationPreset();
    connect(m_scene, &Scene::redrawRequested, this, qOverload<>(&QWidget::update));
    connect(m_scene, &Scene::viewsChanged, this, &Viewport::keepOverlaysHere); // views opened later
    connect(m_scene, &Scene::elementsAltered, this, [this] {
        if (!m_sectionPlanes.empty())
            rebuildSections();
        // D98: the construction grid grows with the model (redrawn only when the model leaves it)
        if (!m_construction.IsNull()) {
            Bnd_Box box;
            for (const auto& b : m_scene->batches)
                box.Add(b->visibleBounds());
            if (!box.IsVoid()) {
                double x0, y0, z0, x1, y1, z1;
                box.Get(x0, y0, z0, x1, y1, z1);
                const QRectF& e = m_constructionExtent;
                if (x0 < e.left() || y0 < e.top() || x1 > e.right() || y1 > e.bottom())
                    displayConstructionGrid();
            }
        }
    });
}

void Viewport::setPlanView(double elevation)
{
    const bool wasPlan = m_planView || m_sketchView;
    m_planView = true;
    m_sketchView = false;
    m_planElevation = elevation;
    m_workOrigin = gp_Pnt(0.0, 0.0, elevation);
    m_workNormal = gp_Dir(0.0, 0.0, 1.0);
    AbortViewAnimation();
    eraseViewCube(); // D76: plans have no cube
    ensureNorthArrow(); // D92: the plan north indicator
    m_view->Camera()->SetProjectionType(Graphic3d_Camera::Projection_Orthographic);
    m_view->SetProj(V3d_Zpos); // looking down, north (+Y) up
    m_view->Camera()->SetUp(
        gp_Dir(-std::sin(m_planRotation), std::cos(m_planRotation), 0.0));
    m_view->Invalidate();
    applyNavigationPreset();
    if (!wasPlan && (!m_markerData.isEmpty() || !m_annotationData.isEmpty()))
        displayAnnotations(); // section/elevation markers and drafting (D84) belong to the plan
    if (!wasPlan && ensureWindow())
        displayConstructionGrid(); // D98: plans only
    m_needFit = true;
    if (ensureWindow() && width() > 32 && height() > 32) {
        fitModel();
        m_needFit = false;
    }
    update();
}

void Viewport::setPlanRotation(double radians)
{
    m_planRotation = radians;
    if (!m_planView)
        return;
    ensureWindow();
    m_view->Camera()->SetUp(
        gp_Dir(-std::sin(radians), std::cos(radians), 0.0));
    m_view->Invalidate();
    update();
}

void Viewport::set3DView()
{
    const bool wasPlan = m_planView || m_sketchView;
    m_planView = false;
    m_sketchView = false;
    m_workOrigin = gp_Pnt(0.0, 0.0, m_workZ);
    AbortViewAnimation();
    eraseNorthArrow(); // D92: the north indicator belongs to plans
    if (wasPlan)
        displayConstructionGrid(); // D98: removed in 3D
    m_view->SetProj(HomeOrientation);
    applyProjection(); // this view's perspective setting comes back
    applyNavigationPreset();
    if (wasPlan && (!m_markerData.isEmpty() || !m_annotationData.isEmpty()))
        displayAnnotations();
    if (ensureWindow())
        fitAll();
    update();
}

bool Viewport::pointOnPlane(int x, int y, double z, gp_Pnt* out)
{
    if (!ensureWindow())
        return false;
    double px = 0, py = 0, pz = 0, vx = 0, vy = 0, vz = 0;
    m_view->ConvertWithProj(x, y, px, py, pz, vx, vy, vz);
    if (std::abs(vz) < 1e-9)
        return false;
    const double t = (z - pz) / vz;
    *out = gp_Pnt(px + t * vx, py + t * vy, z);
    return true;
}

bool Viewport::pointOnWorkPlane(int x, int y, gp_Pnt* out)
{
    if (!ensureWindow())
        return false;
    double px = 0, py = 0, pz = 0, vx = 0, vy = 0, vz = 0;
    m_view->ConvertWithProj(x, y, px, py, pz, vx, vy, vz);
    // D219: intersect the view ray with the plane through (0, 0, m_workZ) whose normal is
    // m_workNormal. A level plane (normal 0, 0, 1) reduces to the height-only intersection.
    const double denom = m_workNormal.X() * vx + m_workNormal.Y() * vy + m_workNormal.Z() * vz;
    if (std::abs(denom) < 1e-9)
        return false;
    const double t = (m_workNormal.X() * (m_workOrigin.X() - px) + m_workNormal.Y() * (m_workOrigin.Y() - py)
                         + m_workNormal.Z() * (m_workOrigin.Z() - pz))
        / denom;
    *out = gp_Pnt(px + t * vx, py + t * vy, pz + t * vz);
    return true;
}

double Viewport::workPlaneElevationAt(double x, double y) const
{
    // D219: the plane (p - p0) . n = 0 with p0 = (0, 0, m_workZ). A near-vertical plane (nz ~ 0)
    // keeps the work height: a plan point then has no single elevation on the plane.
    if (std::abs(m_workNormal.Z()) < 1e-9)
        return m_workZ;
    return m_workZ - (m_workNormal.X() * x + m_workNormal.Y() * y) / m_workNormal.Z();
}

void Viewport::applyNavigationPreset()
{
    auto& gestures = ChangeMouseGestureMap();
    gestures.Clear();
    gestures.Bind(Aspect_VKeyMouse_MiddleButton, AIS_MouseGesture_Pan);
    // Plans are not orbited (Revit/ArchiCAD): Shift+middle pans there too.
    gestures.Bind(Aspect_VKeyMouse_MiddleButton | Aspect_VKeyFlags_SHIFT,
        (m_planView || m_sketchView) ? AIS_MouseGesture_Pan : AIS_MouseGesture_RotateOrbit);
    // Left-drag draws a selection box; with Ctrl/Shift it adds/toggles like a click does.
    gestures.Bind(Aspect_VKeyMouse_LeftButton, AIS_MouseGesture_SelectRectangle);
    gestures.Bind(Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_CTRL, AIS_MouseGesture_SelectRectangle);
    gestures.Bind(Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_SHIFT, AIS_MouseGesture_SelectRectangle);
    // Alt+drag selects through: hidden elements inside the box too.
    gestures.Bind(Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_ALT, AIS_MouseGesture_SelectRectangle);
    auto& schemes = ChangeMouseSelectionSchemes();
    schemes.Clear();
    schemes.Bind(Aspect_VKeyMouse_LeftButton, AIS_SelectionScheme_Replace);
    schemes.Bind(Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_CTRL, AIS_SelectionScheme_Add);
    schemes.Bind(Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_SHIFT, AIS_SelectionScheme_XOR);
    schemes.Bind(Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_ALT, AIS_SelectionScheme_Replace);
    SetRotationMode(AIS_RotationMode_PickLast);
    SetStickToRayOnZoom(true); // wheel zoom goes toward the point under the cursor
}

AIS_SelectionScheme Viewport::selectionSchemeFor(Aspect_VKeyMouse button, Aspect_VKeyFlags flags) const
{
    AIS_SelectionScheme scheme = AIS_SelectionScheme_UNKNOWN;
    MouseSelectionSchemes().Find(button | flags, scheme);
    return scheme;
}

QSet<QString> Viewport::selectedSet() const
{
    const QStringList list = selectedGuids();
    return QSet<QString>(list.begin(), list.end());
}

std::optional<QSet<QString>> Viewport::visibleIn(int x0, int y0, int x1, int y1)
{
    if (!ensureWindow() || m_scene->nextIdBase > ElementBatch::maxId())
        return std::nullopt;
    int w = 0, h = 0;
    m_view->Window()->Size(w, h);
    if (w <= 0 || h <= 0)
        return std::nullopt;
    return idsInImage(w, h, x0, y0, x1, y1);
}

std::optional<QSet<QString>> Viewport::idsInImage(int w, int h, int x0, int y0, int x1, int y1)
{
    const auto ids = renderIds(w, h);
    if (!ids)
        return std::nullopt;
    QSet<int> seen;
    const int xa = std::clamp(std::min(x0, x1), 0, w - 1), xb = std::clamp(std::max(x0, x1), 0, w - 1);
    const int ya = std::clamp(std::min(y0, y1), 0, h - 1), yb = std::clamp(std::max(y0, y1), 0, h - 1);
    for (int y = ya; y <= yb; ++y)
        for (int x = xa; x <= xb; ++x) {
            const int id = ids->at(x, y);
            if (id > 0)
                seen.insert(id);
        }
    QSet<QString> out;
    for (int id : std::as_const(seen)) {
        const QString g = guidOfId(id);
        if (!g.isEmpty())
            out.insert(g);
    }
    return out;
}

int Viewport::IdImage::at(int x, int y) const
{
    if (x < 0 || y < 0 || x >= width || y >= height)
        return 0;
    // Image_PixMap's RawValue already counts rows from the top whatever the memory order (it walks
    // TopToDown): flipping the row again here read the image upside down.
    const uint8_t* p = image->RawValue(size_t(y), size_t(x));
    const int r = bgr ? p[2] : p[0], g = p[1], b = bgr ? p[0] : p[2];
    return ElementBatch::idFromRgb(toLinear[size_t(r)], toLinear[size_t(g)], toLinear[size_t(b)]);
}

std::optional<Viewport::IdImage> Viewport::renderIds(int w, int h)
{
    // Draw every element in its id colour on grey, without highlights or lines, into an offscreen
    // image of the view; clip planes still apply, hidden elements are not drawn. Everything that is
    // not an element (annotations and room labels, the grid, the view cube, previews, underlays) is
    // left out of this view meanwhile: it would cover the elements behind it.
    const Quantity_Color background = m_view->BackgroundColor();
    // A mid grey that is never a valid id; how it comes back tells whether the buffer sRGB-encodes.
    m_view->SetBackgroundColor(Quantity_Color(128 / 255.0, 128 / 255.0, 128 / 255.0, Quantity_TOC_RGB));
    const int viewId = m_view->View()->Identification();
    NCollection_List<Handle(AIS_InteractiveObject)> shown;
    m_context->DisplayedObjects(shown);
    std::vector<Handle(AIS_InteractiveObject)> setAside;
    for (const Handle(AIS_InteractiveObject)& o : shown) {
        if (!Handle(ElementBatch)::DownCast(o).IsNull())
            continue;
        if (!o->ViewAffinity().IsNull() && !o->ViewAffinity()->IsVisible(viewId))
            continue; // not shown in this view anyway
        m_context->SetViewAffinity(o, m_view, false);
        setAside.push_back(o);
    }
    m_context->ClearDetected(false);
    m_context->UnhilightSelected(false);
    for (const auto& b : m_scene->batches)
        m_context->SetDisplayMode(b, ElementBatch::Ids, false);
    IdImage out;
    out.image = std::make_shared<Image_PixMap>();
    out.width = w;
    out.height = h;
    V3d_ImageDumpOptions options;
    options.Width = w;
    options.Height = h;
    options.BufferType = Graphic3d_BT_RGB;
    const bool ok = m_view->ToPixMap(*out.image, options);
    const int mode = m_scene->displayMode();
    for (const auto& b : m_scene->batches)
        m_context->SetDisplayMode(b, mode, false);
    m_view->SetBackgroundColor(background);
    for (const auto& o : setAside)
        m_context->SetViewAffinity(o, m_view, true);
    m_context->HilightSelected(false);
    update();
    if (!ok)
        return std::nullopt;

    const Image_PixMap& image = *out.image;
    out.bgr = image.Format() == Image_Format_BGR || image.Format() == Image_Format_BGR32;
    // Calibrate: background pixels read ~128 (stored as is) or ~188 (sRGB-encoded on output).
    int linearHits = 0, srgbHits = 0;
    for (int y = 0; y < h; y += 7)
        for (int x = 0; x < w; x += 7) {
            const uint8_t* p = image.RawValue(size_t(y), size_t(x));
            if (std::abs(p[0] - 128) <= 2 && p[0] == p[1] && p[1] == p[2])
                ++linearHits;
            else if (std::abs(p[0] - 188) <= 2 && p[0] == p[1] && p[1] == p[2])
                ++srgbHits;
        }
    for (int i = 0; i < 256; ++i) {
        const double c = i / 255.0;
        const double l = srgbHits > linearHits ? (c <= 0.04045 ? c / 12.92 : std::pow((c + 0.055) / 1.055, 2.4)) : c;
        out.toLinear[size_t(i)] = int(std::lround(l * 255.0));
    }
    return out;
}

QString Viewport::guidOfId(int id) const
{
    if (id <= 0)
        return QString();
    const auto it = std::upper_bound(m_scene->idBases.begin(), m_scene->idBases.end(), id - 1);
    if (it == m_scene->idBases.begin())
        return QString();
    const size_t b = size_t(std::distance(m_scene->idBases.begin(), it) - 1);
    const int index = id - 1 - m_scene->idBases[b];
    if (index < m_scene->batches[b]->elementCount() && !m_scene->batches[b]->isRetired(index))
        return m_scene->batches[b]->guid(index);
    return QString();
}

// The id image for a width x height span (metres): 2048 pixels on its long side, more for a long or
// wide drawing (a site elevation is hundreds of metres by a dozen: 2048 x 64 pixels would merge
// every element), aiming at 3 cm a pixel, at most 8192 pixels a side and 16 Mpixels in all.
static std::pair<int, int> idImageSize(double width, double height)
{
    width = std::max(width, 1e-3);
    height = std::max(height, 1e-3);
    const double longest = std::max(width, height);
    double ppm = std::max(2048.0 / longest, std::min(1.0 / 0.03, 8192.0 / longest));
    ppm = std::min(ppm, std::sqrt(16.0e6 / (width * height)));
    return {std::clamp(int(std::lround(width * ppm)), 64, 8192), std::clamp(int(std::lround(height * ppm)), 64, 8192)};
}

// An orthographic Graphic3d_Camera's scale is the image's smaller side: its height for a wide image,
// its width for a tall one. The scale that shows a width x height span (metres) at this aspect.
static double orthoScale(double width, double height, double aspect)
{
    return aspect >= 1.0 ? std::max(height, width / aspect) : std::max(width, height * aspect);
}

std::optional<QSet<QString>> Viewport::visibleFrom(QPointF p1, QPointF p2, QPointF look, double z0, double z1, double depth)
{
    const QPointF d = p2 - p1;
    const double len = std::hypot(d.x(), d.y());
    if (!ensureWindow() || m_scene->batches.empty() || m_scene->nextIdBase > ElementBatch::maxId() || len < 1e-6 || z1 <= z0)
        return std::nullopt;
    const QPointF u = d / len;
    QPointF n(-u.y(), u.x());
    if (QPointF::dotProduct(look - p1, n) < 0)
        n = -n;
    // Keep only what the drawing can see: behind the cut line, within the line's ends (and the
    // depth); the view's own cuts (plan cut, section box) are set aside meanwhile.
    std::vector<Handle(Graphic3d_ClipPlane)> planes;
    auto keep = [&](QPointF at, QPointF towards) {
        planes.push_back(new Graphic3d_ClipPlane(gp_Pln(gp_Pnt(at.x(), at.y(), 0), gp_Dir(towards.x(), towards.y(), 0))));
    };
    keep(p1, n);
    keep(p1, u);
    keep(p2, -u);
    if (depth >= 0)
        keep(p1 + n * depth, -n);
    for (const auto& plane : m_clipPlanes)
        m_view->RemoveClipPlane(plane);
    for (const auto& b : m_scene->batches)
        for (const auto& plane : planes)
            b->AddClipPlane(plane);
    Handle(Graphic3d_Camera) saved = new Graphic3d_Camera();
    saved->Copy(m_view->Camera());
    const Handle(Graphic3d_Camera)& camera = m_view->Camera();
    const QPointF mid = (p1 + p2) / 2;
    const double zm = (z0 + z1) / 2, height = z1 - z0;
    camera->SetProjectionType(Graphic3d_Camera::Projection_Orthographic);
    camera->SetUp(gp_Dir(0, 0, 1));
    camera->SetCenter(gp_Pnt(mid.x(), mid.y(), zm));
    camera->SetEye(gp_Pnt(mid.x() - n.x() * 10, mid.y() - n.y() * 10, zm));
    // The image has the drawing's proportions.
    const auto [w, h] = idImageSize(len, height);
    camera->SetScale(orthoScale(len * 1.02, height * 1.02, double(w) / h));
    camera->SetAspect(double(w) / h);
    m_view->ZFitAll();
    const auto ids = idsInImage(w, h, 0, 0, w - 1, h - 1);
    for (const auto& b : m_scene->batches)
        for (const auto& plane : planes)
            b->RemoveClipPlane(plane);
    for (const auto& plane : m_clipPlanes)
        m_view->AddClipPlane(plane);
    m_view->Camera()->Copy(saved);
    m_view->Invalidate();
    update();
    return ids;
}

std::optional<QSet<QString>> Viewport::visibleFromPlan(const Bnd_Box& bounds, double elevation, double cut, double floor)
{
    if (!ensureWindow() || m_scene->batches.empty() || m_scene->nextIdBase > ElementBatch::maxId() || bounds.IsVoid())
        return std::nullopt;
    double x0, y0, z0, x1, y1, z1;
    bounds.Get(x0, y0, z0, x1, y1, z1);
    const double cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    const double cutZ = elevation + cut, floorZ = elevation - floor;
    // Keep what the plan cuts and projects: below the cut plane, down to the floor.
    std::vector<Handle(Graphic3d_ClipPlane)> planes;
    planes.push_back(new Graphic3d_ClipPlane(gp_Pln(gp_Pnt(0, 0, cutZ), gp_Dir(0, 0, -1))));
    planes.push_back(new Graphic3d_ClipPlane(gp_Pln(gp_Pnt(0, 0, floorZ), gp_Dir(0, 0, 1))));
    for (const auto& plane : m_clipPlanes)
        m_view->RemoveClipPlane(plane);
    for (const auto& b : m_scene->batches)
        for (const auto& plane : planes)
            b->AddClipPlane(plane);
    Handle(Graphic3d_Camera) saved = new Graphic3d_Camera();
    saved->Copy(m_view->Camera());
    const Handle(Graphic3d_Camera)& camera = m_view->Camera();
    const double w = std::max(x1 - x0, 1e-3), h = std::max(y1 - y0, 1e-3);
    camera->SetProjectionType(Graphic3d_Camera::Projection_Orthographic);
    camera->SetUp(gp_Dir(0, 1, 0)); // north up, looking straight down
    camera->SetCenter(gp_Pnt(cx, cy, elevation));
    camera->SetEye(gp_Pnt(cx, cy, cutZ + 10.0));
    const auto [px, py] = idImageSize(w, h);
    camera->SetScale(orthoScale(w * 1.02, h * 1.02, double(px) / py));
    camera->SetAspect(double(px) / py);
    m_view->ZFitAll();
    const auto ids = idsInImage(px, py, 0, 0, px - 1, py - 1);
    for (const auto& b : m_scene->batches)
        for (const auto& plane : planes)
            b->RemoveClipPlane(plane);
    for (const auto& plane : m_clipPlanes)
        m_view->AddClipPlane(plane);
    m_view->Camera()->Copy(saved);
    m_view->Invalidate();
    update();
    return ids;
}

QJsonObject Viewport::planGeometry(const QStringList& guids, double cutZ, double floorZ) const
{
    const QSet<QString> wanted(guids.begin(), guids.end());
    QJsonArray cut, proj;
    bool any = false;
    double x0 = 0, y0 = 0, x1 = 0, y1 = 0;
    auto loops_json = [&](const std::vector<std::vector<gp_Pnt2d>>& loops) {
        QJsonArray out;
        for (const auto& loop : loops) {
            QJsonArray pts;
            for (const auto& p : loop) {
                pts.append(QJsonArray{p.X(), p.Y()});
                if (!any) {
                    x0 = x1 = p.X();
                    y0 = y1 = p.Y();
                    any = true;
                } else {
                    x0 = std::min(x0, p.X());
                    x1 = std::max(x1, p.X());
                    y0 = std::min(y0, p.Y());
                    y1 = std::max(y1, p.Y());
                }
            }
            out.append(pts);
        }
        return out;
    };
    for (const auto& b : m_scene->batches) {
        for (int i = 0; i < b->elementCount(); ++i) {
            if (b->isHidden(i))
                continue;
            const QString g = b->guid(i);
            if (!wanted.contains(g))
                continue;
            const auto c = b->sectionLoops(i, cutZ); // the element crosses the cut: draw it as cut
            if (!c.empty()) {
                cut.append(QJsonObject{{"guid", g}, {"loops", loops_json(c)}});
                continue;
            }
            const Bnd_Box bb = b->elementBounds(i); // below the cut: draw its top outline in projection
            if (bb.IsVoid())
                continue;
            double bx0, by0, bz0, bx1, by1, bz1;
            bb.Get(bx0, by0, bz0, bx1, by1, bz1);
            const double zTop = std::min(bz1, cutZ) - 1e-3;
            if (zTop <= floorZ)
                continue;
            const auto p = b->sectionLoops(i, zTop);
            if (p.empty())
                continue;
            proj.append(QJsonObject{{"guid", g}, {"loops", loops_json(p)}});
        }
    }
    return QJsonObject{{"cut", cut}, {"proj", proj}, {"bounds", QJsonArray{x0, y0, x1, y1}}};
}

QJsonObject Viewport::viewGeometry(const QStringList& guids, const gp_Ax2& view, const gp_Pln* section, const Bnd_Box& bounds)
{
    const QSet<QString> wanted(guids.begin(), guids.end());
    const gp_Ax3 ax3(view);
    const gp_Dir toward(ax3.Direction());
    auto to_view = [&](const gp_Pnt& p) {
        const gp_Vec d(ax3.Location(), p);
        return QPointF(d.Dot(gp_Vec(ax3.XDirection())), d.Dot(gp_Vec(ax3.YDirection())));
    };
    // Hidden-line removal by depth: render the front-most element per pixel from the drawing camera (id
    // colours), then keep only the parts of each projected edge whose pixel belongs to that element.
    // Without a window (headless) every facing edge is kept.
    std::optional<IdImage> ids;
    double cx = 0, cy = 0, spanX = 1, spanY = 1; // the image's centre and size in view metres
    if (ensureWindow() && !m_scene->batches.empty() && m_scene->nextIdBase <= ElementBatch::maxId()
        && !bounds.IsVoid()) {
        double x0, y0, z0, x1, y1, z1;
        bounds.Get(x0, y0, z0, x1, y1, z1);
        double vx0 = 1e30, vy0 = 1e30, vx1 = -1e30, vy1 = -1e30;
        for (double xx : {x0, x1})
            for (double yy : {y0, y1})
                for (double zz : {z0, z1}) {
                    const QPointF v = to_view(gp_Pnt(xx, yy, zz));
                    vx0 = std::min(vx0, v.x());
                    vx1 = std::max(vx1, v.x());
                    vy0 = std::min(vy0, v.y());
                    vy1 = std::max(vy1, v.y());
                }
        // A margin: the edges on the bounds' rim still land inside the image.
        const double vw = std::max(vx1 - vx0, 1e-3) * 1.04, vh = std::max(vy1 - vy0, 1e-3) * 1.04;
        const auto [iw, ih] = idImageSize(vw, vh);
        const double aspect = double(iw) / ih;
        const double scale = orthoScale(vw, vh, aspect);
        spanX = aspect >= 1.0 ? scale * aspect : scale;
        spanY = aspect >= 1.0 ? scale : scale / aspect;
        cx = (vx0 + vx1) / 2;
        cy = (vy0 + vy1) / 2;
        Handle(Graphic3d_Camera) saved = new Graphic3d_Camera();
        saved->Copy(m_view->Camera());
        const Handle(Graphic3d_Camera)& cam = m_view->Camera();
        // Centred on the bounds (a section line need not be): right is the view's X, up its Y.
        const gp_Pnt centre(ax3.Location().XYZ() + gp_XYZ(ax3.XDirection().XYZ()) * cx + gp_XYZ(ax3.YDirection().XYZ()) * cy);
        cam->SetProjectionType(Graphic3d_Camera::Projection_Orthographic);
        cam->SetUp(gp_Dir(ax3.YDirection()));
        cam->SetCenter(centre);
        cam->SetEye(gp_Pnt(centre.XYZ() + toward.XYZ() * 10.0));
        cam->SetScale(scale);
        cam->SetAspect(aspect);
        std::vector<Handle(Graphic3d_ClipPlane)> planes;
        if (section != nullptr)
            planes.push_back(new Graphic3d_ClipPlane(*section));
        for (const auto& plane : m_clipPlanes)
            m_view->RemoveClipPlane(plane);
        for (const auto& b : m_scene->batches)
            for (const auto& plane : planes)
                b->AddClipPlane(plane);
        m_view->ZFitAll(); // the depth range of this camera, not the 3D view's
        ids = renderIds(iw, ih);
        for (const auto& b : m_scene->batches)
            for (const auto& plane : planes)
                b->RemoveClipPlane(plane);
        for (const auto& plane : m_clipPlanes)
            m_view->AddClipPlane(plane);
        m_view->Camera()->Copy(saved);
        m_view->Invalidate();
        update();
    }
    // A view point -> image pixel, from the camera set above (no window round trip: the window is a
    // different size, and its integer pixels lose precision).
    auto to_pixel = [&](const QPointF& v) {
        return QPointF((((v.x() - cx) / spanX) + 0.5) * ids->width, (0.5 - (v.y() - cy) / spanY) * ids->height);
    };
    // An edge lies on its element's rim, where half the pixels belong to what is beside or behind it:
    // the element is seen at a point when it owns a pixel within one pixel of it.
    auto owns = [&](double px, double py, int id) {
        const int x = int(std::floor(px)), y = int(std::floor(py));
        for (int dy = -1; dy <= 1; ++dy)
            for (int dx = -1; dx <= 1; ++dx)
                if (ids->at(x + dx, y + dy) == id)
                    return true;
        return false;
    };
    QJsonArray proj;
    for (const auto& b : m_scene->batches) {
        for (int i = 0; i < b->elementCount(); ++i) {
            if (b->isHidden(i))
                continue;
            const QString g = b->guid(i);
            if (!wanted.contains(g))
                continue;
            const int myId = b->idBase() + i + 1;
            QJsonArray lines;
            for (const auto& [a, e] : ElementBatch::featureEdgesFacing(b->chunk(), i, toward)) {
                const QPointF pa = to_view(a), pb = to_view(e);
                if (!ids) {
                    lines.append(QJsonArray{pa.x(), pa.y(), pb.x(), pb.y()});
                    continue;
                }
                const QPointF ia = to_pixel(pa), ib = to_pixel(pb);
                const int n = std::max(2, int(std::ceil(std::hypot(ia.x() - ib.x(), ia.y() - ib.y()))));
                int run = -1;
                for (int k = 0; k <= n; ++k) {
                    const double t = double(k) / n;
                    const bool v = owns(ia.x() + (ib.x() - ia.x()) * t, ia.y() + (ib.y() - ia.y()) * t, myId);
                    if (v && run < 0)
                        run = k;
                    if ((!v || k == n) && run >= 0) {
                        const int end = v ? k : k - 1;
                        if (end > run) {
                            const double t0 = double(run) / n, t1 = double(end) / n;
                            const QPointF q0 = pa + (pb - pa) * t0, q1 = pa + (pb - pa) * t1;
                            lines.append(QJsonArray{q0.x(), q0.y(), q1.x(), q1.y()});
                        }
                        run = -1;
                    }
                }
            }
            if (!lines.isEmpty())
                proj.append(QJsonObject{{"guid", g}, {"lines", lines}});
        }
    }
    return finishViewGeometry(ax3, proj, section);
}

namespace {

// The part of a line where lo <= x <= hi (Liang-Barsky on x only).
bool clipLineX(QPointF a, QPointF b, double lo, double hi, QPointF* a2, QPointF* b2)
{
    double t0 = 0.0, t1 = 1.0;
    const double dx = b.x() - a.x();
    auto accept = [&](double p, double q) {
        if (std::abs(p) < 1e-12)
            return q >= 0.0;
        const double r = q / p;
        if (p < 0) {
            if (r > t1)
                return false;
            if (r > t0)
                t0 = r;
        } else {
            if (r < t0)
                return false;
            if (r < t1)
                t1 = r;
        }
        return true;
    };
    if (!accept(-dx, a.x() - lo) || !accept(dx, hi - a.x()) || t1 < t0)
        return false;
    *a2 = a + (b - a) * t0;
    *b2 = a + (b - a) * t1;
    return std::hypot(b2->x() - a2->x(), b2->y() - a2->y()) > 1e-12;
}

// Sutherland-Hodgman against one vertical bound (`keepAbove`: x >= bound, else x <= bound).
QVector<QPointF> clipPolyX(const QVector<QPointF>& poly, double bound, bool keepAbove)
{
    QVector<QPointF> out;
    if (poly.isEmpty())
        return out;
    const int n = poly.size();
    for (int i = 0; i < n; ++i) {
        const QPointF p = poly[i], q = poly[(i + 1) % n];
        const bool pin = keepAbove ? p.x() >= bound : p.x() <= bound;
        const bool qin = keepAbove ? q.x() >= bound : q.x() <= bound;
        if (pin)
            out << p;
        if (pin != qin) {
            const double t = (bound - p.x()) / (q.x() - p.x());
            out << QPointF(bound, p.y() + (q.y() - p.y()) * t);
        }
    }
    return out;
}

// D110: the model's bounds narrowed to one strip's window, so its hidden-line image has the strip's
// resolution (a curved facade can otherwise be 1% of a whole-building image).
Bnd_Box stripBounds(const Bnd_Box& model, const gp_Ax2& view, double width)
{
    if (model.IsVoid())
        return model;
    double x0, y0, z0, x1, y1, z1;
    model.Get(x0, y0, z0, x1, y1, z1);
    const gp_Ax3 ax3(view);
    const gp_Pnt o = ax3.Location();
    const gp_Dir ux = ax3.XDirection(), uy = ax3.YDirection(), uz = ax3.Direction();
    double loX = 1e30, hiX = -1e30, loY = 1e30, hiY = -1e30, loZ = 1e30, hiZ = -1e30;
    for (double x : {x0, x1})
        for (double y : {y0, y1})
            for (double z : {z0, z1}) {
                const gp_Vec v(o, gp_Pnt(x, y, z));
                const double px = v.Dot(gp_Vec(ux)), py = v.Dot(gp_Vec(uy)), pz = v.Dot(gp_Vec(uz));
                loX = std::min(loX, px); hiX = std::max(hiX, px);
                loY = std::min(loY, py); hiY = std::max(hiY, py);
                loZ = std::min(loZ, pz); hiZ = std::max(hiZ, pz);
            }
    const double half = width / 2.0;
    loX = std::max(loX, -half);
    hiX = std::min(hiX, half);
    if (loX >= hiX) { // the strip lies beside the model: keep its window, the image will be empty
        loX = -half;
        hiX = half;
    }
    Bnd_Box box;
    for (double x : {loX, hiX})
        for (double y : {loY, hiY})
            for (double z : {loZ, hiZ})
                box.Add(gp_Pnt(o.X() + ux.X() * x + uy.X() * y + uz.X() * z,
                    o.Y() + ux.Y() * x + uy.Y() * y + uz.Y() * z,
                    o.Z() + ux.Z() * x + uy.Z() * y + uz.Z() * z));
    return box;
}

} // namespace

QJsonObject Viewport::viewGeometryFolded(const QStringList& guids, const QVector<FoldStrip>& strips,
    const Bnd_Box& bounds)
{
    QJsonArray projOut, cutOut, stripsOut;
    double offset = 0.0;
    QJsonArray firstView;
    for (const FoldStrip& strip : strips) {
        const double lo = -strip.width / 2.0, hi = strip.width / 2.0;
        const double shift = offset + strip.width / 2.0;
        const Bnd_Box stripBox = stripBounds(bounds, strip.view, strip.width);
        const QJsonObject g = viewGeometry(guids, strip.view, strip.section ? &strip.cut : nullptr, stripBox);
        if (firstView.isEmpty())
            firstView = g.value("view").toArray();
        for (const auto& v : g.value("proj").toArray()) {
            const QJsonObject entry = v.toObject();
            QJsonArray lines;
            for (const auto& l : entry.value("lines").toArray()) {
                const QJsonArray p = l.toArray();
                if (p.size() != 4)
                    continue;
                QPointF a(p[0].toDouble(), p[1].toDouble()), b(p[2].toDouble(), p[3].toDouble()), a2, b2;
                if (!clipLineX(a, b, lo, hi, &a2, &b2))
                    continue;
                lines.append(QJsonArray{a2.x() + shift, a2.y(), b2.x() + shift, b2.y()});
            }
            if (!lines.isEmpty())
                projOut.append(QJsonObject{{"guid", entry.value("guid")}, {"lines", lines}});
        }
        for (const auto& v : g.value("cut").toArray()) {
            const QJsonObject entry = v.toObject();
            QJsonArray loops;
            for (const auto& l : entry.value("loops").toArray()) {
                QVector<QPointF> poly;
                for (const auto& q : l.toArray())
                    poly << QPointF(q.toArray().at(0).toDouble(), q.toArray().at(1).toDouble());
                poly = clipPolyX(clipPolyX(poly, lo, true), hi, false);
                if (poly.size() < 3)
                    continue;
                QJsonArray loop;
                for (const QPointF& q : poly)
                    loop.append(QJsonArray{q.x() + shift, q.y()});
                loops.append(loop);
            }
            if (!loops.isEmpty()) {
                QJsonObject out{{"guid", entry.value("guid")}, {"loops", loops}};
                out.insert(QStringLiteral("strip"), stripsOut.size()); // for the layers' world mapping
                cutOut.append(out);
            }
        }
        stripsOut.append(QJsonObject{{"view", g.value("view")}, {"x", shift}});
        offset += strip.width;
    }
    return QJsonObject{{"proj", projOut}, {"cut", cutOut}, {"view", firstView}, {"strips", stripsOut}};
}

QJsonObject Viewport::finishViewGeometry(const gp_Ax3& ax3, const QJsonArray& proj, const gp_Pln* section) const
{
    QJsonArray cut;
    if (section != nullptr) { // the cut plane: filled poché per element (always visible)
        for (const auto& b : m_scene->batches) {
            for (int i = 0; i < b->elementCount(); ++i) {
                if (b->isHidden(i))
                    continue;
                const auto loops = ElementBatch::sectionLoopsPlane(b->chunk(), i, *section);
                if (loops.empty())
                    continue;
                QJsonArray jloops;
                for (const auto& loop : loops) {
                    QJsonArray pts;
                    for (const auto& p : loop) {
                        const gp_Vec d(ax3.Location(), p);
                        pts.append(QJsonArray{d.Dot(gp_Vec(ax3.XDirection())), d.Dot(gp_Vec(ax3.YDirection()))});
                    }
                    jloops.append(pts);
                }
                cut.append(QJsonObject{{"guid", b->guid(i)}, {"loops", jloops}});
            }
        }
    }
    const gp_Dir xd = ax3.XDirection(), yd = ax3.YDirection(), zd = ax3.Direction();
    const gp_Pnt o = ax3.Location();
    // Row-major view->world matrix (the `plane` the SVG overlays read): columns x, y, z, origin.
    const QJsonArray vm = {xd.X(), yd.X(), zd.X(), o.X(), xd.Y(), yd.Y(), zd.Y(), o.Y(),
        xd.Z(), yd.Z(), zd.Z(), o.Z(), 0, 0, 0, 1};
    return QJsonObject{{"proj", proj}, {"cut", cut}, {"view", vm}};
}

void Viewport::keepOnlyVisible(const QSet<QString>& before, AIS_SelectionScheme scheme, int x0, int y0, int x1, int y1)
{
    const auto visible = visibleIn(x0, y0, x1, y1);
    if (!visible)
        return; // cannot tell: keep the select-through result
    const QSet<QString> after = selectedSet();
    // Replace: the result is what the box took, minus what can't be seen. Add/toggle: undo the
    // change for hidden elements (they keep the state they had before the drag).
    const QSet<QString> touched = scheme == AIS_SelectionScheme_Replace ? after : (before - after) + (after - before);
    for (const QString& g : touched) {
        if (visible->contains(g))
            continue;
        const auto it = m_scene->locate.constFind(g);
        if (it != m_scene->locate.constEnd())
            m_context->AddOrRemoveSelected(m_scene->batches[size_t(it->batch)]->owner(it->index), false);
    }
    m_context->UpdateCurrentViewer();
}

void Viewport::handleSelectionPoly(const Handle(AIS_InteractiveContext)& ctx, const Handle(V3d_View)& view)
{
    const auto& points = myUI.Selection.Points;
    const bool rectangle = myUI.Selection.Tool == AIS_ViewSelectionTool_RubberBand && points.Size() == 2;
    const bool through = s_marquee || m_selectThrough || (LastMouseFlags() & Aspect_VKeyFlags_ALT) != 0;
    // D78: right to left is a crossing box (dashed band), left to right a window box (solid band).
    // D155: a marquee always crosses, through hidden geometry.
    const bool crossing = s_marquee || (rectangle && isCrossingBox(points.First().x(), points.Last().x()));
    if (rectangle && !myRubberBand.IsNull())
        myRubberBand->SetLineType(crossing ? Aspect_TOL_DASH : Aspect_TOL_SOLID);
    struct OverlapScope { // the selector takes touched elements only for this crossing box
        const Handle(AIS_InteractiveContext)& c;
        OverlapScope(const Handle(AIS_InteractiveContext)& ctx, bool on) : c(ctx) { c->MainSelector()->AllowOverlapDetection(on); }
        ~OverlapScope() { c->MainSelector()->AllowOverlapDetection(false); }
    } overlap(ctx, crossing);
    if (!rectangle || through) {
        AIS_ViewController::handleSelectionPoly(ctx, view);
        return;
    }
    const NCollection_Vec2<int> a = points.First(), b = points.Last();
    const AIS_SelectionScheme scheme = myUI.Selection.Scheme;
    const QSet<QString> before = selectedSet();
    m_scene->quietSelection = true; // one notification, after hidden elements were dropped
    AIS_ViewController::handleSelectionPoly(ctx, view);
    m_scene->quietSelection = false;
    // We are inside the paint pass: render the id image afterwards.
    QMetaObject::invokeMethod(this, [this, before, scheme, a, b] {
        keepOnlyVisible(before, scheme == AIS_SelectionScheme_UNKNOWN ? AIS_SelectionScheme_Replace : scheme, a.x(), a.y(), b.x(), b.y());
        emit selectionChanged(selectedGuids());
    }, Qt::QueuedConnection);
}

int Viewport::selectInRectangle(int x0, int y0, int x1, int y1, AIS_SelectionScheme scheme, bool through)
{
    if (!ensureWindow())
        return 0;
    const QSet<QString> before = selectedSet();
    m_context->MainSelector()->AllowOverlapDetection(s_marquee || isCrossingBox(x0, x1));
    m_context->SelectRectangle(NCollection_Vec2<int>(std::min(x0, x1), std::min(y0, y1)),
        NCollection_Vec2<int>(std::max(x0, x1), std::max(y0, y1)), m_view, scheme);
    m_context->MainSelector()->AllowOverlapDetection(false);
    m_context->UpdateCurrentViewer();
    if (!through && !m_selectThrough && !s_marquee)
        keepOnlyVisible(before, scheme, x0, y0, x1, y1);
    emit selectionChanged(selectedGuids());
    return m_context->NbSelected();
}

AIS_MouseGesture Viewport::gestureFor(Aspect_VKeyMouse button, Aspect_VKeyFlags flags) const
{
    AIS_MouseGesture gesture = AIS_MouseGesture_NONE;
    MouseGestureMap().Find(button | flags, gesture);
    return gesture;
}

Viewport::~Viewport()
{
    // This view's own overlays leave the shared context; the elements stay for the other views.
    for (const Handle(AIS_InteractiveObject)& o :
         {Handle(AIS_InteractiveObject)(m_preview), Handle(AIS_InteractiveObject)(m_grid),
             Handle(AIS_InteractiveObject)(m_cutOverlay), Handle(AIS_InteractiveObject)(m_cube), m_home, m_northArrow})
        if (!o.IsNull())
            m_context->Remove(o, false);
    for (const auto& a : std::as_const(m_annotations))
        m_context->Remove(a, false);
    for (const auto& prs : std::as_const(m_sections))
        m_context->Remove(prs, false);
    removeUnderlays();
    if (m_scene)
        m_scene->removeView(m_view);
#ifdef __APPLE__
    // m_gl and m_glSurface belong to the scene (one offscreen context for every view on macOS).
#endif
}

bool Viewport::ensureWindow()
{
    if (!m_view->Window().IsNull())
        return true;
#ifdef __APPLE__
    return ensureOffscreen();
#else
    return attachWindow();
#endif
}

#ifndef __APPLE__
bool Viewport::attachWindow()
{
    // Headless platforms have no native window for OpenGL: degrade instead of throwing.
    const QString platform = QGuiApplication::platformName();
    if (platform == QLatin1String("offscreen") || platform == QLatin1String("minimal"))
        return false;
    try {
#ifdef _WIN32
        Handle(WNT_Window) window = new WNT_Window(reinterpret_cast<Aspect_Handle>(winId()));
#else
        Handle(Xw_Window) window = new Xw_Window(m_scene->viewer()->Driver()->GetDisplayConnection(), Aspect_Drawable(winId()));
#endif
        m_view->SetWindow(window);
        if (!window->IsMapped())
            window->Map();
        m_view->MustBeResized();
        return true;
    } catch (const Standard_Failure& e) {
        // Never let an OCCT exception escape into a Qt event handler (it aborts the app).
        qWarning("NicBim: cannot attach the 3D view to its window: %s", e.what());
        return false;
    }
}
#endif

#ifdef __APPLE__
bool Viewport::ensureOffscreen()
{
    if (!m_view->Window().IsNull())
        return true;
    if (!m_gl) {
        if (!m_scene->offGl) {
            QSurfaceFormat format;
            format.setDepthBufferSize(24);
            format.setStencilBufferSize(8);
            format.setVersion(4, 1); // macOS exposes 4.1 at most, and OCCT needs 3.3+
            format.setProfile(QSurfaceFormat::CoreProfile);
            auto* gl = new QOpenGLContext(m_scene);
            gl->setFormat(format);
            if (!gl->create()) {
                qWarning("NicBim: macOS could not create the offscreen OpenGL context");
                return false;
            }
            auto* surface = new QOffscreenSurface(nullptr, m_scene);
            surface->setFormat(gl->format());
            surface->create();
            if (!surface->isValid()) {
                qWarning("NicBim: macOS could not create the offscreen OpenGL surface");
                return false;
            }
            if (!gl->makeCurrent(surface)) {
                qWarning("NicBim: macOS could not make the offscreen context current");
                return false;
            }
            m_scene->offContext = new OpenGl_Context();
            if (!m_scene->offContext->Init(true)) {
                qWarning("NicBim: macOS could not wrap the OpenGL context");
                m_scene->offContext.Nullify();
                gl->doneCurrent();
                return false;
            }
            gl->doneCurrent();
            m_scene->offGl = gl;
            m_scene->offSurface = surface;
        }
        m_gl = m_scene->offGl;
        m_glSurface = m_scene->offSurface;
    }
    if (!m_gl->makeCurrent(m_glSurface)) {
        qWarning("NicBim: macOS could not make the offscreen context current");
        return false;
    }
    const Handle(OpenGl_Context)& context = m_scene->offContext;
    Handle(Aspect_NeutralWindow) window = new Aspect_NeutralWindow();
    const double dpr = devicePixelRatioF();
    window->SetSize(std::max(1, int(width() * dpr)), std::max(1, int(height() * dpr)));
    m_view->SetWindow(window, context->RenderingContext());
    m_view->SetImmediateUpdate(false);
    m_view->View()->Activate();
    m_view->MustBeResized();
    // The first redraw initializes this view's OpenGl_View after the window is attached; without it
    // ToPixMap on a second view produced white.
    m_view->Redraw();
    m_gl->doneCurrent();
    return !m_view->Window().IsNull();
}

#ifdef __APPLE__
void Viewport::renderThrough(const Handle(V3d_View)& target, int width, int height, Image_PixMap& out)
{
    const Handle(Graphic3d_Camera) savedCam = new Graphic3d_Camera(*target->Camera());
    const Handle(Graphic3d_SequenceOfHClipPlane) savedPlanes = target->ClipPlanes();
    const Graphic3d_RenderingParams savedParams = target->RenderingParams();
    const Quantity_Color savedBg = target->BackgroundColor();
    const int targetId = target->View()->Identification();
    const int sourceId = m_view->View()->Identification();
    NCollection_List<Handle(AIS_InteractiveObject)> shown;
    m_context->DisplayedObjects(shown);
    // Show in the target exactly what this view shows: the main view's cube, home button and plan-cut
    // handle must not leak into a plan, and the plan's grid, north arrow and markers must appear.
    std::vector<std::pair<Handle(AIS_InteractiveObject), bool>> changed;
    for (const Handle(AIS_InteractiveObject)& o : shown) {
        const bool sourceVisible = o->ViewAffinity().IsNull() || o->ViewAffinity()->IsVisible(sourceId);
        const bool targetVisible = o->ViewAffinity().IsNull() || o->ViewAffinity()->IsVisible(targetId);
        if (sourceVisible != targetVisible) {
            changed.emplace_back(o, targetVisible);
            m_context->SetViewAffinity(o, target, sourceVisible);
        }
    }
    target->SetCamera(new Graphic3d_Camera(*m_view->Camera()));
    target->SetClipPlanes(m_view->ClipPlanes());
    target->ChangeRenderingParams() = m_view->RenderingParams();
    target->SetBackgroundColor(m_view->BackgroundColor());
    V3d_ImageDumpOptions options;
    options.Width = width;
    options.Height = height;
    options.BufferType = Graphic3d_BT_RGB;
    options.ToAdjustAspect = true;
    target->ToPixMap(out, options);
    target->SetCamera(savedCam);
    target->SetClipPlanes(savedPlanes);
    target->ChangeRenderingParams() = savedParams;
    target->SetBackgroundColor(savedBg);
    for (const auto& [o, visible] : changed)
        m_context->SetViewAffinity(o, target, visible);
    target->Invalidate();
}
#endif

void Viewport::renderOffscreen()
{
    if (!m_gl || !m_glSurface || m_view->Window().IsNull())
        return;
    if (!m_gl->makeCurrent(m_glSurface))
        return;
    Handle(Aspect_NeutralWindow) window = Handle(Aspect_NeutralWindow)::DownCast(m_view->Window());
    const double dpr = devicePixelRatioF();
    const int w = std::max(1, int(width() * dpr));
    const int h = std::max(1, int(height() * dpr));
    int ww = 0, hh = 0;
    if (!window.IsNull())
        window->Size(ww, hh);
    if (!window.IsNull() && (ww != w || hh != h))
        window->SetSize(w, h);
    Image_AlienPixMap image;
    const Handle(V3d_View)& main = m_scene->mainView();
    const bool throughMain = !main.IsNull() && main != m_view;
    const bool rendered = throughMain ? (renderThrough(main, w, h, image), !image.IsEmpty())
                                      : m_view->ToPixMap(image, w, h);
    if (rendered) {
        // D398: the pixmap is BGR on a little-endian machine; read as RGB, red and blue were swapped.
        QImage frame(image.Data(), int(image.SizeX()), int(image.SizeY()), int(image.SizeRowBytes()),
            image.Format() == Image_Format_BGR ? QImage::Format_BGR888 : QImage::Format_RGB888);
        if (!frame.isNull()) {
            // OCCT's buffer holds the bottom row first (the same reason renderImage reads RawValue from
            // the top). Drawing it as it lies showed every macOS view upside down.
            m_frame = frame.mirrored(false, true);
            m_frame.setDevicePixelRatio(dpr);
        }
    }
    m_gl->doneCurrent();
}
#endif

void Viewport::paintEvent(QPaintEvent*)
{
    if (!ensureWindow())
        return;
#ifdef __APPLE__
    // macOS: Qt 6's layer-backed NSView cannot host OCCT's NSOpenGLContext directly. Render the view
    // offscreen with OCCT and paint the frame into the widget instead.
    ensureViewCube();
    ensureNorthArrow();
    m_view->Invalidate();
    // `true` applies the input (zoom, orbit, clicks) and plays preset turns; handleViewRedraw leaves
    // the drawing to renderOffscreen.
    FlushViewEvents(m_context, m_view, true);
    renderOffscreen();
    QPainter painter(this);
    if (m_frame.isNull())
        painter.fillRect(rect(), QColor(238, 240, 242));
    else
        painter.drawImage(QPoint(0, 0), m_frame);
#else
    // One full redraw per paint (one buffer swap). Invalidating the immediate layer here as well
    // made every paint swap twice, waiting two vsyncs, so tool previews lagged behind the mouse;
    // not invalidating at all left the window blank after it was shown or uncovered.
    ensureViewCube();
    ensureNorthArrow();
    m_view->Invalidate();
    FlushViewEvents(m_context, m_view, true);
#endif
    // Wheel zoom is applied while flushing the view events: report it after.
    if (const double zoom = zoomPercent(); std::abs(zoom - m_lastZoom) > 0.5) {
        m_lastZoom = zoom;
        emit zoomChanged(zoom);
    }
    emit painted();
}

void Viewport::recreateWindow()
{
    if (m_view->Window().IsNull())
        return;
#ifdef __APPLE__
    m_frame = QImage();
    update();
#else
    // Replace the native window in one step. Detaching first (SetWindow with a null handle) crashes
    // OCCT's Cocoa backend, which dereferences the size window during init.
    attachWindow();
    update();
#endif
}

void Viewport::ensureWindowSize()
{
    if (m_view->Window().IsNull() || !isVisible())
        return;
#ifdef __APPLE__
    Handle(Aspect_NeutralWindow) window = Handle(Aspect_NeutralWindow)::DownCast(m_view->Window());
    const double dpr = devicePixelRatioF();
    if (!window.IsNull())
        window->SetSize(std::max(1, int(width() * dpr)), std::max(1, int(height() * dpr)));
    update();
    return;
#else
    m_view->MustBeResized();
    // A tab hidden while the window was resized can keep the old native window size; when shown again
    // the model is drawn off-centre with a black gap above it and clicks no longer line up. If the size
    // still does not match, attach a fresh native window.
    int ww = 0, hh = 0;
    m_view->Window()->Size(ww, hh);
    const double dpr = devicePixelRatioF();
    if (ww != int(std::lround(width() * dpr)) || hh != int(std::lround(height() * dpr)))
        recreateWindow();
#endif
}

void Viewport::resizeEvent(QResizeEvent*)
{
#ifdef __APPLE__
    // A plan tab is built before the dock gives it a size: its first fit framed the model for a tiny
    // widget, which showed an empty plan. Fit once the tab has a real size.
    if (width() > 32 && height() > 32 && m_fitScale > 0.0 && !m_view->Window().IsNull()
        && std::abs(m_view->Scale() - m_fitScale) < 1e-6) {
        fitModel(); // still at the fit zoom (not moved by the user): frame it for the new size
    }
    QTimer::singleShot(0, this, [this] { update(); });
#else
    if (!m_view->Window().IsNull())
        m_view->MustBeResized();
    // After the layout settles, check that the native window took the new size.
    QTimer::singleShot(0, this, [this] { ensureWindowSize(); });
#endif
}

void Viewport::showEvent(QShowEvent* event)
{
    QWidget::showEvent(event);
#ifdef __APPLE__
    QTimer::singleShot(0, this, [this] { update(); });
#else
    if (!m_view->Window().IsNull())
        m_view->MustBeResized(); // a tab hidden while the window was resized kept the old viewport
    QTimer::singleShot(0, this, [this] { ensureWindowSize(); });
#endif
}

NCollection_Vec2<int> Viewport::toPixels(const QPointF& p) const
{
    const double r = devicePixelRatioF();
    return NCollection_Vec2<int>(int(std::lround(p.x() * r)), int(std::lround(p.y() * r)));
}

bool Viewport::workPoint(const QPointF& widgetPos, QPointF* point, double* tolerance)
{
    const NCollection_Vec2<int> px = toPixels(widgetPos);
    gp_Pnt a, b;
    if (!pointOnWorkPlane(px.x(), px.y(), &a) || !pointOnWorkPlane(px.x() + 10, px.y(), &b))
        return false;
    if (m_sketchView) {
        const gp_Vec va(m_sketchOrigin, a), vb(m_sketchOrigin, b);
        const gp_Vec ux(m_sketchX.X(), m_sketchX.Y(), m_sketchX.Z());
        const gp_Vec uy(m_sketchY.X(), m_sketchY.Y(), m_sketchY.Z());
        *point = QPointF(va.Dot(ux), va.Dot(uy));
        const double u = vb.Dot(ux), v = vb.Dot(uy);
        *tolerance = std::hypot(point->x() - u, point->y() - v);
    } else {
        *point = QPointF(a.X(), a.Y());
        *tolerance = a.Distance(b);
    }
    return true;
}

void Viewport::setSketchPlane(const gp_Pnt& origin, const gp_Dir& x, const gp_Dir& y, const gp_Dir& normal)
{
    m_sketchView = true;
    m_planView = false;
    m_sketchOrigin = origin;
    m_sketchX = x;
    m_sketchY = y;
    m_sketchNormal = normal;
    m_workOrigin = origin;
    m_workNormal = normal;
    m_workZ = origin.Z();
    AbortViewAnimation();
    eraseViewCube();
    eraseNorthArrow();
    m_view->Camera()->SetProjectionType(Graphic3d_Camera::Projection_Orthographic);
    m_view->Camera()->SetUp(y);
    m_view->SetAt(origin.X(), origin.Y(), origin.Z());
    const gp_Pnt eye = origin.Translated(gp_Vec(normal.X(), normal.Y(), normal.Z()) * -100.0);
    m_view->SetEye(eye.X(), eye.Y(), eye.Z());
    m_view->Camera()->SetScale(10.0);
    m_view->Invalidate();
    applyNavigationPreset();
    displayAnnotations();
    update();
}

void Viewport::setDrawingMode(bool on, double workPlaneZ)
{
    m_drawingMode = on;
    if (m_sketchView) {
        m_workZ = m_sketchOrigin.Z();
        m_workOrigin = m_sketchOrigin;
        m_workNormal = m_sketchNormal;
    } else {
        m_workZ = workPlaneZ;
        m_workOrigin = gp_Pnt(0.0, 0.0, workPlaneZ);
    }
    if (on)
        m_context->ClearDetected(false); // no hover highlight while drawing
    else
        setWallPreview(std::nullopt, 0, 0);
    setCursor(on ? Qt::CrossCursor : Qt::ArrowCursor);
}

void Viewport::setWallPreview(const std::optional<std::pair<QPointF, QPointF>>& axis, double thickness, double height,
    double offset)
{
    QVector<PreviewBox> boxes;
    if (axis && thickness > 0 && height > 0) {
        QPointF a = axis->first, b = axis->second;
        const QPointF d = b - a;
        const double len = std::hypot(d.x(), d.y());
        if (len > 1e-9 && offset != 0.0) { // shift to the left of the drawing direction
            const QPointF left(-d.y() / len * offset, d.x() / len * offset);
            a += left;
            b += left;
        }
        const double za = workPlaneElevationAt(a.x(), a.y());
        const double zb = workPlaneElevationAt(b.x(), b.y());
        boxes.push_back({a, b, thickness, std::min(za, zb), std::max(za, zb) + height});
    }
    setPreviewBoxes(boxes);
}

namespace {

// Grid axes as dashed lines with text tags; display only (no selection modes).
class GridLinesPrs : public AIS_InteractiveObject {
public:
    GridLinesPrs(QVector<Viewport::GridLine> lines, double z)
        : m_lines(std::move(lines))
        , m_z(z)
    {
    }
    void Compute(const Handle(PrsMgr_PresentationManager)&, const Handle(Prs3d_Presentation)& prs, const int) override
    {
        if (m_lines.isEmpty())
            return;
        Handle(Graphic3d_ArrayOfSegments) arr = new Graphic3d_ArrayOfSegments(int(m_lines.size()) * 2);
        for (const auto& l : m_lines) {
            arr->AddVertex(gp_Pnt(l.a.x(), l.a.y(), m_z));
            arr->AddVertex(gp_Pnt(l.b.x(), l.b.y(), m_z));
        }
        Handle(Graphic3d_Group) lines = prs->NewGroup();
        lines->SetGroupPrimitivesAspect(new Graphic3d_AspectLine3d(Quantity_Color(0.35, 0.45, 0.65, Quantity_TOC_RGB), Aspect_TOL_DASH, 1.0));
        lines->AddPrimitiveArray(arr);
        Handle(Prs3d_TextAspect) text = new Prs3d_TextAspect();
        text->SetColor(Quantity_Color(0.15, 0.25, 0.55, Quantity_TOC_RGB));
        text->SetHeight(14);
        Handle(Graphic3d_Group) labels = prs->NewGroup();
        for (const auto& l : m_lines)
            for (const QPointF& p : {l.a, l.b})
                Prs3d_Text::Draw(labels, text, TCollection_ExtendedString(l.tag.toUtf8().constData(), true), gp_Pnt(p.x(), p.y(), m_z));
    }
    void ComputeSelection(const Handle(SelectMgr_Selection)&, const int) override {}

private:
    QVector<Viewport::GridLine> m_lines;
    double m_z;
};

} // namespace

// D98: the construction grid: thin light lines, the main ones a little darker (Archicad's look).
class ConstructionGridPrs : public AIS_InteractiveObject {
public:
    ConstructionGridPrs(std::vector<std::pair<gp_Pnt, gp_Pnt>> minor, std::vector<std::pair<gp_Pnt, gp_Pnt>> major)
        : m_minor(std::move(minor))
        , m_major(std::move(major))
    {
    }
    void Compute(const Handle(PrsMgr_PresentationManager)&, const Handle(Prs3d_Presentation)& prs, const int) override
    {
        auto add = [&](const std::vector<std::pair<gp_Pnt, gp_Pnt>>& segs, const Quantity_Color& colour) {
            if (segs.empty())
                return;
            Handle(Graphic3d_ArrayOfSegments) arr = new Graphic3d_ArrayOfSegments(int(segs.size()) * 2);
            for (const auto& [a, b] : segs) {
                arr->AddVertex(a);
                arr->AddVertex(b);
            }
            Handle(Graphic3d_Group) g = prs->NewGroup();
            g->SetGroupPrimitivesAspect(new Graphic3d_AspectLine3d(colour, Aspect_TOL_SOLID, 1.0));
            g->AddPrimitiveArray(arr);
        };
        add(m_minor, Quantity_Color(0.80, 0.83, 0.87, Quantity_TOC_RGB));
        add(m_major, Quantity_Color(0.62, 0.68, 0.77, Quantity_TOC_RGB));
    }
    void ComputeSelection(const Handle(SelectMgr_Selection)&, const int) override {}

private:
    std::vector<std::pair<gp_Pnt, gp_Pnt>> m_minor, m_major;
};

void Viewport::setConstructionGrid(const ConstructionGrid& grid)
{
    m_constructionGrid = grid;
    displayConstructionGrid();
}

void Viewport::displayConstructionGrid()
{
    if (!m_construction.IsNull()) {
        m_context->Remove(m_construction, false);
        m_construction.Nullify();
    }
    m_constructionLines = 0;
    const ConstructionGrid& g = m_constructionGrid;
    if (!g.show || !m_planView || g.spacing <= 0) {
        update();
        return;
    }
    // The model's extent (or 20 m around the origin), plus a margin, in the grid's own frame.
    Bnd_Box box;
    for (const auto& b : m_scene->batches)
        box.Add(b->visibleBounds());
    double x0 = -10, y0 = -10, x1 = 10, y1 = 10;
    if (!box.IsVoid()) {
        double z0, z1;
        box.Get(x0, y0, z0, x1, y1, z1);
    }
    const double margin = std::max(10.0, 2 * g.spacing);
    x0 -= margin, y0 -= margin, x1 += margin, y1 += margin;
    m_constructionExtent = QRectF(QPointF(x0, y0), QPointF(x1, y1)); // the model may grow this far first
    const double c = std::cos(g.angle), s = std::sin(g.angle);
    double u0 = 1e30, u1 = -1e30, v0 = 1e30, v1 = -1e30;
    for (double x : {x0, x1})
        for (double y : {y0, y1}) {
            const double dx = x - g.origin.x(), dy = y - g.origin.y();
            const double u = dx * c + dy * s, v = -dx * s + dy * c;
            u0 = std::min(u0, u), u1 = std::max(u1, u), v0 = std::min(v0, v), v1 = std::max(v1, v);
        }
    const int subdivisions = std::max(1, g.subdivisions);
    double step = g.spacing / subdivisions;
    const double span = std::max(u1 - u0, v1 - v0);
    const bool minorShown = span / step <= 1500; // too dense to read: main lines only
    if (!minorShown)
        step = g.spacing;
    if (span / step > 1500) { // even the main lines are too many
        update();
        return;
    }
    auto world = [&](double u, double v) {
        return gp_Pnt(g.origin.x() + u * c - v * s, g.origin.y() + u * s + v * c, g.z);
    };
    std::vector<std::pair<gp_Pnt, gp_Pnt>> minor, major;
    const long long ku0 = (long long)std::floor(u0 / step), ku1 = (long long)std::ceil(u1 / step);
    const long long kv0 = (long long)std::floor(v0 / step), kv1 = (long long)std::ceil(v1 / step);
    const long long every = minorShown ? subdivisions : 1;
    for (long long k = ku0; k <= ku1; ++k) {
        const double u = k * step;
        (k % every == 0 ? major : minor).push_back({world(u, kv0 * step), world(u, kv1 * step)});
    }
    for (long long k = kv0; k <= kv1; ++k) {
        const double v = k * step;
        (k % every == 0 ? major : minor).push_back({world(ku0 * step, v), world(ku1 * step, v)});
    }
    m_constructionLines = int(minor.size() + major.size());
    m_construction = new ConstructionGridPrs(std::move(minor), std::move(major));
    m_context->Display(m_construction, 0, -1, false);
    keepHere(m_construction);
    update();
}

namespace {

// Cut sections: filled outlines (unlit) plus bold borders, drawn just inside the kept half-space.
// D73: one part per style (the element's fill pen and cut line); no fill colour = outline only.
struct SectionPart {
    std::vector<std::vector<gp_Pnt>> loops;
    std::optional<Quantity_Color> fill;
    Quantity_Color line;
    float width = 2.0f;
    uint16_t pattern = 0xFFFF;
    // D96: the cut fill's hatch (drawn in `hatchColour` over `fill`, the background), per element group
    std::optional<FillPattern> hatch;
    Quantity_Color hatchColour;
    std::vector<std::vector<int>> groups; // loops hatched together (an element's, holes included)
};
constexpr double kScreenMetresPerMm = 0.025; // D96: cut fills hatch at 1:25, fine enough for wall layers

class SectionPrs : public AIS_InteractiveObject {
public:
    SectionPrs(std::vector<SectionPart> parts, const gp_Pln& plane)
        : m_parts(std::move(parts))
        , m_plane(plane)
    {
    }
    void Compute(const Handle(PrsMgr_PresentationManager)&, const Handle(Prs3d_Presentation)& prs, const int) override
    {
        gp_Pnt origin;
        gp_Dir u, v;
        planeBasis(m_plane, &origin, &u, &v);
        const gp_Dir n = m_plane.Axis().Direction();
        // A hair inside the kept half-space, so the fill never z-fights with the cut faces.
        const gp_Vec lift = gp_Vec(n) * 1e-4;
        auto liftPnt = [&](const gp_Pnt& p) {
            const gp_Vec d(origin, p);
            return gp_Pnt(origin.XYZ() + u.XYZ() * d.Dot(gp_Vec(u)) + v.XYZ() * d.Dot(gp_Vec(v)) + lift.XYZ());
        };
        for (const SectionPart& part : m_parts) {
            int triangles = 0, segments = 0;
            std::vector<std::vector<uint32_t>> tris;
            for (const auto& loop : part.loops) {
                QVector<QPointF> poly;
                for (const auto& p : loop) {
                    const gp_Vec d(origin, p);
                    poly << QPointF(d.Dot(gp_Vec(u)), d.Dot(gp_Vec(v)));
                }
                tris.push_back(part.fill ? PolygonTool::triangulate(poly) : std::vector<uint32_t>{});
                triangles += int(tris.back().size() / 3);
                segments += int(loop.size());
            }
            if (triangles > 0) {
                Handle(Graphic3d_ArrayOfTriangles) fill = new Graphic3d_ArrayOfTriangles(triangles * 3);
                for (size_t l = 0; l < part.loops.size(); ++l)
                    for (uint32_t i : tris[l]) {
                        const gp_Pnt p = liftPnt(part.loops[l][i]);
                        fill->AddVertex(p);
                    }
                Handle(Graphic3d_Group) g = prs->NewGroup();
                Handle(Graphic3d_AspectFillArea3d) aspect = new Graphic3d_AspectFillArea3d();
                aspect->SetInteriorStyle(Aspect_IS_SOLID);
                aspect->SetInteriorColor(*part.fill);
                aspect->SetShadingModel(Graphic3d_TypeOfShadingModel_Unlit);
                aspect->SetFaceCulling(Graphic3d_TypeOfBackfacingModel_DoubleSided);
                g->SetGroupPrimitivesAspect(aspect);
                g->AddPrimitiveArray(fill);
            }
            if (part.hatch) { // D96: the pattern, in the plane's own 2D frame (neighbours line up)
                std::vector<std::array<double, 4>> segs;
                for (const auto& group : part.groups) {
                    std::vector<std::vector<QPointF>> loops2d;
                    for (int l : group) {
                        std::vector<QPointF> poly;
                        for (const auto& p : part.loops[size_t(l)]) {
                            const gp_Vec d(origin, p);
                            poly.emplace_back(d.Dot(gp_Vec(u)), d.Dot(gp_Vec(v)));
                        }
                        loops2d.push_back(std::move(poly));
                    }
                    const auto h = Graphics::hatch(loops2d, *part.hatch, kScreenMetresPerMm);
                    segs.insert(segs.end(), h.begin(), h.end());
                }
                if (!segs.empty()) {
                    Handle(Graphic3d_ArrayOfSegments) arr = new Graphic3d_ArrayOfSegments(int(segs.size()) * 2);
                    auto at = [&](double x, double y) {
                        return gp_Pnt(origin.XYZ() + u.XYZ() * x + v.XYZ() * y + lift.XYZ() * 0.5); // in front of the fill
                    };
                    for (const auto& s : segs) {
                        arr->AddVertex(at(s[0], s[1]));
                        arr->AddVertex(at(s[2], s[3]));
                    }
                    Handle(Graphic3d_Group) g = prs->NewGroup();
                    g->SetGroupPrimitivesAspect(new Graphic3d_AspectLine3d(part.hatchColour, Aspect_TOL_SOLID, 1.0f));
                    g->AddPrimitiveArray(arr);
                }
            }
            if (segments > 0) {
                Handle(Graphic3d_ArrayOfSegments) lines = new Graphic3d_ArrayOfSegments(segments * 2);
                for (const auto& loop : part.loops)
                    for (size_t i = 0; i < loop.size(); ++i) {
                        lines->AddVertex(liftPnt(loop[i]));
                        lines->AddVertex(liftPnt(loop[(i + 1) % loop.size()]));
                    }
                Handle(Graphic3d_AspectLine3d) aspect = new Graphic3d_AspectLine3d(part.line, Aspect_TOL_SOLID, part.width);
                if (part.pattern != 0xFFFF)
                    aspect->SetLinePattern(part.pattern);
                Handle(Graphic3d_Group) g = prs->NewGroup();
                g->SetGroupPrimitivesAspect(aspect);
                g->AddPrimitiveArray(lines);
            }
        }
    }
    void ComputeSelection(const Handle(SelectMgr_Selection)&, const int) override {}

private:
    std::vector<SectionPart> m_parts;
    gp_Pln m_plane;
};

bool samePlane(const gp_Pln& a, const gp_Pln& b)
{
    const gp_Dir na = a.Axis().Direction(), nb = b.Axis().Direction();
    return na.Dot(nb) > 1 - 1e-9
        && std::abs(gp_Vec(a.Location(), b.Location()).Dot(gp_Vec(na))) < 1e-7;
}

// Keep the part of a section loop inside another cut's kept half-space (Sutherland-Hodgman).
std::vector<gp_Pnt> clipLoop(const std::vector<gp_Pnt>& loop, const gp_Pln& clip)
{
    const gp_Pnt o = clip.Location();
    const gp_Dir n = clip.Axis().Direction();
    auto side = [&](const gp_Pnt& p) { return gp_Vec(o, p).Dot(gp_Vec(n)); };
    std::vector<gp_Pnt> out;
    for (size_t i = 0; i < loop.size(); ++i) {
        const gp_Pnt& a = loop[i];
        const gp_Pnt& b = loop[(i + 1) % loop.size()];
        const double da = side(a), db = side(b);
        if (da >= -1e-9)
            out.push_back(a);
        if ((da > 1e-9 && db < -1e-9) || (da < -1e-9 && db > 1e-9)) {
            const double t = da / (da - db);
            out.emplace_back(a.X() + t * (b.X() - a.X()), a.Y() + t * (b.Y() - a.Y()),
                a.Z() + t * (b.Z() - a.Z()));
        }
    }
    // Consecutive duplicates make triangulation unhappy.
    std::vector<gp_Pnt> clean;
    for (const gp_Pnt& p : out)
        if (clean.empty() || clean.back().Distance(p) > 1e-9)
            clean.push_back(p);
    if (clean.size() > 1 && clean.front().Distance(clean.back()) < 1e-9)
        clean.pop_back();
    return clean.size() >= 3 ? clean : std::vector<gp_Pnt>{};
}

} // namespace

void Viewport::setSectionHeight(std::optional<double> z)
{
    if (!z) {
        setSectionPlanes({}, {});
        return;
    }
    const gp_Pln plane(gp_Pnt(0, 0, *z), gp_Dir(0, 0, -1)); // keep below
    setSectionPlanes({plane}, {plane});
}

void Viewport::setSectionPlanes(const std::vector<gp_Pln>& keepRegion, const std::vector<gp_Pln>& sectionPlanes)
{
    m_sectionKeep = keepRegion;
    m_sectionPlanes = sectionPlanes;
    rebuildSections();
}

void Viewport::rebuildSections()
{
    for (const auto& prs : std::as_const(m_sections))
        m_context->Remove(prs, false);
    m_sections.clear();
    m_sectionElements = 0;
    m_sectionPlaneCount = 0;
    m_pocheSkipped = false;
    if (m_sectionPlanes.empty()) {
        update();
        return;
    }
    // Poché means a section loop per element for every cut plane. On a very large model that is
    // minutes of OCCT work; the clip planes still cut correctly, only the cut fills are left out.
    std::size_t visible = 0;
    for (const auto& b : m_scene->batches)
        for (int i = 0; i < b->elementCount(); ++i)
            if (!b->isHidden(i))
                ++visible;
    if (visible > 20'000) {
        m_pocheSkipped = true;
        update();
        return;
    }
    // One part per style: elements without a style keep the dark fill and bold black outline.
    const Graphics& g = m_scene->graphics;
    auto occ = [](const QColor& c) { return Quantity_Color(c.redF(), c.greenF(), c.blueF(), Quantity_TOC_sRGB); };
    QSet<QString> cutElements;
    for (const gp_Pln& section : m_sectionPlanes) {
        std::vector<SectionPart> parts;
        QHash<QString, size_t> partOf; // style key -> index in parts
        int loopCount = 0;
        for (const auto& b : m_scene->batches)
            for (int i = 0; i < b->elementCount(); ++i) {
                if (b->isHidden(i))
                    continue;
                auto element = ElementBatch::sectionLoopsPlane(b->chunk(), i, section);
                if (element.empty())
                    continue;
                std::vector<std::vector<gp_Pnt>> clipped;
                for (auto& loop : element) {
                    for (const gp_Pln& clip : m_sectionKeep) {
                        if (samePlane(section, clip))
                            continue;
                        loop = clipLoop(loop, clip);
                        if (loop.empty())
                            break;
                    }
                    if (!loop.empty())
                        clipped.push_back(std::move(loop));
                }
                if (clipped.empty())
                    continue;
                cutElements.insert(b->guid(i));
                const ElementStyle* st = g.styleOf(b->guid(i));
                SectionPart part;
                part.fill = Quantity_Color(0.25, 0.25, 0.27, Quantity_TOC_RGB);
                part.line = Quantity_Color(Quantity_NOC_BLACK);
                if (st) {
                    part.fill = st->fill.isValid() ? std::optional<Quantity_Color>(occ(st->fill)) : std::nullopt;
                    part.line = occ(st->cut.color);
                    part.width = std::max(Graphics::pixels(st->cut.weight, true), 1.0f); // cuts stay bold
                    part.pattern = Graphics::pattern(st->cut.dash);
                }
                // D96: a composite is cut layer by layer (Archicad): each layer's fill with thin separator
                // lines, then the element's outline over them with the cut pen.
                const LayerBands* bands = st && st->fill.isValid() ? g.layersOf(b->guid(i)) : nullptr;
                if (bands) {
                    const gp_Dir axis(bands->axis[0], bands->axis[1], bands->axis[2]);
                    const gp_Pnt origin(bands->origin[0], bands->origin[1], bands->origin[2]);
                    for (int k = 0; k + 1 < bands->bounds.size(); ++k) {
                        const double lo = std::min(bands->bounds[k], bands->bounds[k + 1]);
                        const double hi = std::max(bands->bounds[k], bands->bounds[k + 1]);
                        if (hi - lo < 1e-6)
                            continue;
                        const gp_Pln from(origin.Translated(gp_Vec(axis) * lo), axis);
                        const gp_Pln to(origin.Translated(gp_Vec(axis) * hi), axis.Reversed());
                        SectionPart layer;
                        layer.fill = bands->fills[k].isValid() ? std::optional<Quantity_Color>(occ(bands->fills[k])) : std::nullopt;
                        layer.line = part.line;
                        layer.width = 1.0f;
                        const QString patternName = k < bands->patterns.size() ? bands->patterns[k] : QString();
                        if (const FillPattern* fp = g.fillPattern(patternName); fp && layer.fill) {
                            layer.hatch = *fp; // the fill pen draws the pattern over the background
                            layer.hatchColour = *layer.fill;
                            const QColor bg = k < bands->backgrounds.size() ? bands->backgrounds[k] : QColor();
                            layer.fill = bg.isValid() ? occ(bg) : ElementBatch::background();
                        }
                        const QString lkey = QStringLiteral("layer|%1|%2|%3").arg(
                            bands->fills[k].isValid() ? bands->fills[k].name() : QString(), st->cut.color.name(),
                            patternName + QLatin1Char('|') + (k < bands->backgrounds.size() ? bands->backgrounds[k].name() : QString()));
                        auto lit = partOf.constFind(lkey);
                        if (lit == partOf.constEnd()) {
                            lit = partOf.insert(lkey, parts.size());
                            parts.push_back(layer);
                        }
                        std::vector<int> group;
                        for (const auto& l : clipped) {
                            std::vector<gp_Pnt> piece = clipLoop(clipLoop(l, from), to);
                            if (piece.size() >= 3) {
                                group.push_back(int(parts[*lit].loops.size()));
                                parts[*lit].loops.push_back(std::move(piece));
                                ++loopCount;
                            }
                        }
                        if (!group.empty())
                            parts[*lit].groups.push_back(std::move(group));
                    }
                    part.fill = std::nullopt; // the outline only: the layers are filled
                }
                if (const FillPattern* fp = st && part.fill ? g.fillPattern(st->pattern) : nullptr) { // D96
                    part.hatch = *fp;
                    part.hatchColour = *part.fill;
                    part.fill = st->background.isValid() ? occ(st->background) : ElementBatch::background();
                }
                const QString key = st ? QStringLiteral("%1|%2|%3|%4|%5").arg(part.fill ? st->fill.name() : QString(),
                    st->cut.color.name()).arg(part.width).arg(part.pattern).arg(0)
                        + QLatin1Char('|') + (part.hatch ? st->pattern + st->background.name() : QString())
                                       : QStringLiteral("default");
                auto it = partOf.constFind(key);
                if (it == partOf.constEnd()) {
                    it = partOf.insert(key, parts.size());
                    parts.push_back(part);
                }
                std::vector<int> group;
                for (auto& l : clipped) {
                    group.push_back(int(parts[*it].loops.size()));
                    parts[*it].loops.push_back(std::move(l));
                    ++loopCount;
                }
                parts[*it].groups.push_back(std::move(group));
            }
        if (loopCount > 0) {
            Handle(SectionPrs) prs = new SectionPrs(std::move(parts), section);
            m_context->Display(prs, 0, -1, false);
            keepHere(prs);
            m_sections.push_back(prs);
            ++m_sectionPlaneCount;
        }
    }
    m_sectionElements = cutElements.size();
    update();
}

namespace {

// The owner of an annotation's sensitive entities: carries its guid for selection.
class AnnotationOwner : public SelectMgr_EntityOwner {
public:
    AnnotationOwner(const Handle(SelectMgr_SelectableObject)& prs, const QString& guid)
        : SelectMgr_EntityOwner(prs, 5)
        , m_guid(guid)
    {
    }
    const QString& guid() const { return m_guid; }

private:
    QString m_guid;
};

// One plan annotation: lines (dimension, mark circle) and its text, on top of the model.
class AnnotationPrs : public AIS_InteractiveObject {
public:
    // `ink`: the pen's colour and width (D73); nullopt keeps the kind's own colours (markers, rooms).
    AnnotationPrs(Viewport::Annotation a, double z, std::optional<std::pair<Quantity_Color, float>> ink = std::nullopt,
        std::optional<Quantity_Color> background = std::nullopt, std::optional<Quantity_Color> outline = std::nullopt,
        const gp_Trsf& plane = gp_Trsf())
        : m_a(std::move(a))
        , m_z(z)
        , m_ink(std::move(ink))
        , m_background(std::move(background))
        , m_outline(std::move(outline))
    {
        if (plane.Form() != gp_Identity)
            SetLocalTransformation(plane);
        SetZLayer(Graphic3d_ZLayerId_Topmost);
    }
    const QString& guid() const { return m_a.guid; }
    // Null until the annotation is selectable (not on a locked layer).
    const Handle(SelectMgr_EntityOwner)& owner() const { return m_owner; }

    void Compute(const Handle(PrsMgr_PresentationManager)&, const Handle(Prs3d_Presentation)& prs, const int) override
    {
        const bool marker = isMarker();
        const bool room = m_a.kind == QLatin1String("room");
        const Quantity_Color ink = m_ink ? m_ink->first
            : m_a.kind == QLatin1String("mark") ? Quantity_Color(0.75, 0.15, 0.1, Quantity_TOC_RGB)
            : room ? Quantity_Color(0.1, 0.45, 0.3, Quantity_TOC_RGB)
            : marker ? Quantity_Color(0.1, 0.3, 0.75, Quantity_TOC_RGB)
                     : Quantity_Color(0.1, 0.1, 0.12, Quantity_TOC_RGB);
        if (m_a.isDrafting() && m_a.area.size() >= 3 && (m_a.solid || m_background)) {
            // D84: the fill's area, just under its lines (solid: the pen's colour; else its background pen)
            const std::vector<uint32_t> tris = PolygonTool::triangulate(m_a.area);
            if (!tris.empty()) {
                Handle(Graphic3d_ArrayOfTriangles) fill = new Graphic3d_ArrayOfTriangles(int(tris.size()));
                for (uint32_t i : tris)
                    fill->AddVertex(gp_Pnt(m_a.area[int(i)].x(), m_a.area[int(i)].y(), m_z - 0.004));
                Handle(Graphic3d_AspectFillArea3d) aspect = new Graphic3d_AspectFillArea3d();
                aspect->SetInteriorStyle(Aspect_IS_SOLID);
                aspect->SetInteriorColor(m_a.solid ? ink : *m_background);
                aspect->SetShadingModel(Graphic3d_TypeOfShadingModel_Unlit);
                aspect->SetFaceCulling(Graphic3d_TypeOfBackfacingModel_DoubleSided);
                Handle(Graphic3d_Group) g = prs->NewGroup();
                g->SetGroupPrimitivesAspect(aspect);
                g->AddPrimitiveArray(fill);
            }
        }
        for (const QVector<QPointF>& solid : m_a.solids) { // D87: filled in the pen's colour
            const std::vector<uint32_t> tris = PolygonTool::triangulate(solid);
            if (tris.empty())
                continue;
            Handle(Graphic3d_ArrayOfTriangles) fill = new Graphic3d_ArrayOfTriangles(int(tris.size()));
            for (uint32_t i : tris)
                fill->AddVertex(gp_Pnt(solid[int(i)].x(), solid[int(i)].y(), m_z - 0.001));
            Handle(Graphic3d_AspectFillArea3d) aspect = new Graphic3d_AspectFillArea3d();
            aspect->SetInteriorStyle(Aspect_IS_SOLID);
            aspect->SetInteriorColor(ink);
            aspect->SetShadingModel(Graphic3d_TypeOfShadingModel_Unlit);
            aspect->SetFaceCulling(Graphic3d_TypeOfBackfacingModel_DoubleSided);
            Handle(Graphic3d_Group) g = prs->NewGroup();
            g->SetGroupPrimitivesAspect(aspect);
            g->AddPrimitiveArray(fill);
        }
        if (!m_a.hatch.isEmpty()) { // solid hatch lines, thin, in the pen's colour
            Handle(Graphic3d_ArrayOfSegments) arr = new Graphic3d_ArrayOfSegments(int(m_a.hatch.size()) * 2);
            for (const QLineF& l : m_a.hatch) {
                arr->AddVertex(gp_Pnt(l.x1(), l.y1(), m_z - 0.002));
                arr->AddVertex(gp_Pnt(l.x2(), l.y2(), m_z - 0.002));
            }
            Handle(Graphic3d_Group) g = prs->NewGroup();
            g->SetGroupPrimitivesAspect(new Graphic3d_AspectLine3d(ink, Aspect_TOL_SOLID, 1.0f));
            g->AddPrimitiveArray(arr);
        }
        const std::vector<std::pair<gp_Pnt, gp_Pnt>> segs = segments();
        if (!segs.empty() && !(m_a.isDrafting() && m_a.outlinePen == 0)) {
            Handle(Graphic3d_ArrayOfSegments) arr = new Graphic3d_ArrayOfSegments(int(segs.size()) * 2);
            for (const auto& s : segs) {
                arr->AddVertex(s.first);
                arr->AddVertex(s.second);
            }
            Handle(Graphic3d_Group) lines = prs->NewGroup();
            const float width = m_ink ? std::max(m_ink->second, 1.0f) : (room ? 1.0f : 1.5f);
            Handle(Graphic3d_AspectLine3d) aspect = new Graphic3d_AspectLine3d(
                m_outline ? *m_outline : ink, room ? Aspect_TOL_DOT : Aspect_TOL_SOLID, width);
            if (!m_a.dash.isEmpty()) // D84: the drafting shape's line type
                aspect->SetLinePattern(Graphics::pattern(m_a.dash));
            lines->SetGroupPrimitivesAspect(aspect);
            lines->AddPrimitiveArray(arr);
        }
        Handle(Prs3d_TextAspect) text = new Prs3d_TextAspect();
        text->SetColor(ink);
        if (marker) {
            text->SetHeight(14); // markers are symbols: screen-sized
        } else {
            // Slice 15: text size is in millimetres on paper; drawings print it at that size. On
            // screen it stays readable at any zoom, in proportion (2.5 mm -> 15 px).
            text->SetHeight(std::clamp(m_a.size * 6.0, 8.0, 72.0));
        }
        if (marker || room || m_a.kind == QLatin1String("dimension") || m_a.kind == QLatin1String("mark")) {
            text->SetHorizontalJustification(Graphic3d_HTA_CENTER); // centred on the line / in the circle
            text->SetVerticalJustification(Graphic3d_VTA_CENTER);
        } else if (m_a.kind == QLatin1String("leader")) {
            text->SetVerticalJustification(Graphic3d_VTA_CENTER);
        }
        if (m_a.symbol) { // D87: each label at its place, sized like the annotations' text
            for (const Viewport::Annotation::Label& l : m_a.labels) {
                if (l.text.isEmpty())
                    continue;
                Handle(Prs3d_TextAspect) aspect = new Prs3d_TextAspect();
                aspect->SetColor(ink);
                aspect->SetHeight(std::clamp(l.size * 6.0, 8.0, 72.0));
                aspect->SetHorizontalJustification(l.anchor < 0 ? Graphic3d_HTA_LEFT
                        : l.anchor > 0                            ? Graphic3d_HTA_RIGHT
                                                                  : Graphic3d_HTA_CENTER);
                aspect->SetVerticalJustification(Graphic3d_VTA_CENTER);
                Handle(Graphic3d_Group) group = prs->NewGroup();
                Prs3d_Text::Draw(group, aspect, TCollection_ExtendedString(l.text.toUtf8().constData(), true), at(l.at));
            }
            return;
        }
        if (m_a.isDrafting() && !m_a.labelAt) // lines, arcs, circles, fills without their area: no text
            return;
        if (m_a.isDrafting()) {
            text->SetHorizontalJustification(Graphic3d_HTA_CENTER);
            text->SetVerticalJustification(Graphic3d_VTA_CENTER);
        }
        Handle(Graphic3d_Group) group = prs->NewGroup();
        for (const auto& [value, at] : labels())
            Prs3d_Text::Draw(group, text, TCollection_ExtendedString(value.toUtf8().constData(), true), at);
    }

    void ComputeSelection(const Handle(SelectMgr_Selection)& selection, const int mode) override
    {
        if (mode != 0)
            return;
        if (m_owner.IsNull())
            m_owner = new AnnotationOwner(this, m_a.guid);
        const Handle(SelectMgr_EntityOwner)& owner = m_owner;
        // A room is picked by its stamp only: its outline lies on the wall faces.
        if (m_a.kind != QLatin1String("room"))
            for (const auto& s : segments())
                selection->Add(new Select3D_SensitiveSegment(owner, s.first, s.second));
        Handle(Select3D_SensitivePoint) point = new Select3D_SensitivePoint(owner, anchor());
        point->SetSensitivityFactor(12);
        selection->Add(point);
    }

private:
    gp_Pnt at(QPointF p) const { return gp_Pnt(p.x(), p.y(), m_z); }
    bool isMarker() const
    {
        return (m_a.kind == QLatin1String("section") || m_a.kind == QLatin1String("elevation")) && m_a.points.size() >= 3;
    }
    // A marker's line direction u and the unit normal n towards the side it looks at (first segment).
    bool markerFrame(QPointF* u, QPointF* n) const
    {
        if (m_a.points.size() < 3)
            return false;
        const QPointF a = m_a.points[0], b = m_a.points[1], d = b - a;
        const double len = std::hypot(d.x(), d.y());
        if (len < 1e-9)
            return false;
        *u = d / len;
        *n = QPointF(-u->y(), u->x());
        if (QPointF::dotProduct(m_a.points.last() - a, *n) < 0)
            *n = -*n;
        return true;
    }

    // A dimension chain's measured points and their projections on the dimension line (parallel to
    // first-last, through the last point given); false if degenerate.
    bool chain(QVector<QPointF>* measured, QVector<QPointF>* onLine, QPointF* u, QPointF* n) const
    {
        if (m_a.kind != QLatin1String("dimension") || m_a.points.size() < 3)
            return false;
        *measured = m_a.points.mid(0, m_a.points.size() - 1);
        const QPointF a = measured->first(), b = measured->last(), o = m_a.points.last(), d = b - a;
        const double len = std::hypot(d.x(), d.y());
        if (len < 1e-9)
            return false;
        *u = d / len;
        *n = QPointF(-u->y(), u->x());
        const double off = QPointF::dotProduct(o - a, *n);
        onLine->clear();
        for (const QPointF& p : *measured)
            *onLine << p + *n * (off - QPointF::dotProduct(p - a, *n));
        if (off < 0)
            *n = -*n; // n points away from what is measured
        return true;
    }

    std::vector<std::pair<QString, gp_Pnt>> labels() const
    {
        std::vector<std::pair<QString, gp_Pnt>> out;
        QVector<QPointF> measured, onLine;
        QPointF u, n;
        if (chain(&measured, &onLine, &u, &n)) { // one measurement per segment, just off the line
            const QStringList texts = m_a.text.split(QLatin1Char(' '), Qt::SkipEmptyParts);
            for (int i = 0; i + 1 < onLine.size(); ++i)
                out.push_back({i < texts.size() ? texts[i] : QString(), at((onLine[i] + onLine[i + 1]) / 2 + n * 0.12)});
            return out;
        }
        out.push_back({m_a.text, anchor()});
        return out;
    }

    gp_Pnt anchor() const
    {
        if (m_a.symbol && !m_a.labels.isEmpty())
            return at(m_a.labels.first().at);
        if (m_a.isDrafting()) // the area label, or the first point
            return m_a.labelAt ? at(*m_a.labelAt) : (m_a.points.isEmpty() ? gp_Pnt(0, 0, m_z) : at(m_a.points.first()));
        if (m_a.kind == QLatin1String("dimension")) {
            const auto l = labels();
            return l.empty() ? gp_Pnt(0, 0, m_z) : l.front().second;
        }
        if (m_a.kind == QLatin1String("leader") && m_a.points.size() >= 2)
            return at(m_a.points.last() + QPointF(0.1, 0));
        QPointF u, n;
        if (isMarker() && markerFrame(&u, &n)) { // the name beside the start of the line, behind it
            const QPointF last = m_a.points[m_a.points.size() - 2];
            return m_a.kind == QLatin1String("section")
                ? at(m_a.points[0] - u * 0.6)
                : at((m_a.points[0] + last) * 0.5 - n * 0.6);
        }
        return m_a.points.isEmpty() ? gp_Pnt(0, 0, m_z) : at(m_a.points.first());
    }

    std::vector<std::pair<gp_Pnt, gp_Pnt>> segments() const
    {
        std::vector<std::pair<gp_Pnt, gp_Pnt>> out;
        if (m_a.isDrafting() || m_a.symbol) {
            for (const auto& curve : m_a.curves)
                for (int i = 0; i + 1 < curve.size(); ++i)
                    out.push_back({at(curve[i]), at(curve[i + 1])});
            return out;
        }
        QVector<QPointF> measured, onLine;
        QPointF u, n;
        if (chain(&measured, &onLine, &u, &n)) {
            for (int i = 0; i < measured.size(); ++i)
                out.push_back({at(measured[i]), at(onLine[i])});
            out.push_back({at(onLine.first()), at(onLine.last())});
            const double t = 0.12; // architectural ticks at every point of the chain
            for (const QPointF& p : onLine)
                out.push_back({at(p - (u + n) * t), at(p + (u + n) * t)});
        } else if (m_a.kind == QLatin1String("leader") && m_a.points.size() >= 2) {
            for (int i = 0; i + 1 < m_a.points.size(); ++i)
                out.push_back({at(m_a.points[i]), at(m_a.points[i + 1])});
            const QPointF tip = m_a.points[0], d = m_a.points[1] - tip;
            const double len = std::hypot(d.x(), d.y());
            if (len > 1e-9) { // the arrowhead
                const QPointF v = d / len, w(-v.y(), v.x());
                out.push_back({at(tip), at(tip + v * 0.25 + w * 0.08)});
                out.push_back({at(tip), at(tip + v * 0.25 - w * 0.08)});
            }
        } else if (QPointF u, n; isMarker() && markerFrame(&u, &n)) {
            const QVector<QPointF> path = m_a.points.mid(0, m_a.points.size() - 1);
            if (!m_a.curves.isEmpty()) {
                for (const auto& curve : m_a.curves)
                    for (int i = 0; i + 1 < curve.size(); ++i)
                        out.push_back({at(curve[i]), at(curve[i + 1])});
            } else {
                for (int i = 0; i + 1 < path.size(); ++i)
                    out.push_back({at(path[i]), at(path[i + 1])});
            }
            auto segNormal = [&](int i) {
                const QPointF d = path[i + 1] - path[i];
                const double len = std::hypot(d.x(), d.y());
                QPointF sn = len < 1e-9 ? n : QPointF(-d.y() / len, d.x() / len);
                if (QPointF::dotProduct(sn, n) < 0)
                    sn = -sn;
                return sn;
            };
            if (m_a.kind == QLatin1String("section")) {
                // Archicad-style: a flag at each end with an arrow towards the side looked at.
                const QPointF dLast = path.last() - path[path.size() - 2];
                const double lenLast = std::hypot(dLast.x(), dLast.y());
                const QPointF dirLast = lenLast > 1e-9 ? dLast / lenLast : u;
                struct End { QPointF e, dir, sn; };
                const End ends[] = {{path.first(), u, segNormal(0)},
                    {path.last(), dirLast, segNormal(std::max(0, int(path.size()) - 2))}};
                for (const End& end : ends) {
                    const QPointF tip = end.e + end.sn * 0.8;
                    out.push_back({at(end.e), at(tip)});
                    out.push_back({at(tip), at(tip - end.sn * 0.25 + end.dir * 0.15)});
                    out.push_back({at(tip), at(tip - end.sn * 0.25 - end.dir * 0.15)});
                }
                for (int i = 1; i + 1 < path.size(); ++i) { // a tick at each bend
                    const QPointF sn = segNormal(i);
                    out.push_back({at(path[i]), at(path[i] + sn * 0.35)});
                }
            } else { // elevation (Archicad): a triangle pointing where it looks, ends as short ticks
                for (const QPointF& e : {path.first(), path.last()})
                    out.push_back({at(e), at(e + n * 0.4)});
                const QVector<QPointF> line = m_a.curves.isEmpty() ? path : m_a.curves.first();
                double total = 0.0;
                for (int i = 0; i + 1 < line.size(); ++i)
                    total += std::hypot(line[i + 1].x() - line[i].x(), line[i + 1].y() - line[i].y());
                double walked = 0.0;
                QPointF m = (path.first() + path.last()) / 2, dir = u;
                bool found = false;
                for (int i = 0; !found && i + 1 < line.size(); ++i) {
                    const QPointF d = line[i + 1] - line[i];
                    const double len = std::hypot(d.x(), d.y());
                    if (len < 1e-9)
                        continue;
                    if (walked + len >= total / 2) {
                        m = line[i] + d * ((total / 2 - walked) / len);
                        dir = d / len;
                        found = true;
                    }
                    walked += len;
                }
                QPointF en(-dir.y(), dir.x());
                if (QPointF::dotProduct(en, n) < 0)
                    en = -en;
                const QPointF tip = m + en * 0.6, l = m - dir * 0.4, r = m + dir * 0.4;
                out.push_back({at(l), at(r)});
                out.push_back({at(l), at(tip)});
                out.push_back({at(tip), at(r)});
            }
        } else if (m_a.kind == QLatin1String("room") && m_a.points.size() >= 4) { // the outline, after the stamp point
            for (int i = 1; i < m_a.points.size(); ++i)
                out.push_back({at(m_a.points[i]), at(m_a.points[i + 1 < m_a.points.size() ? i + 1 : 1])});
        } else if (m_a.kind == QLatin1String("mark") && !m_a.points.isEmpty()) {
            const QPointF c = m_a.points.first();
            const int n = 32;
            const double r = 0.4;
            for (int i = 0; i < n; ++i) {
                const double t0 = 2 * M_PI * i / n, t1 = 2 * M_PI * (i + 1) / n;
                out.push_back({at(c + QPointF(std::cos(t0), std::sin(t0)) * r), at(c + QPointF(std::cos(t1), std::sin(t1)) * r)});
            }
        }
        return out;
    }

    Viewport::Annotation m_a;
    double m_z;
    std::optional<std::pair<Quantity_Color, float>> m_ink;
    std::optional<Quantity_Color> m_background;
    std::optional<Quantity_Color> m_outline;
    Handle(SelectMgr_EntityOwner) m_owner;
};

} // namespace

bool Viewport::Annotation::isDrafting() const
{
    return kind == QLatin1String("line") || kind == QLatin1String("polyline") || kind == QLatin1String("arc")
        || kind == QLatin1String("circle") || kind == QLatin1String("fill") || kind == QLatin1String("spline");
}

QVector<QPointF> Viewport::annotationPoints(const QString& guid) const
{
    for (const Annotation& a : m_annotationData)
        if (a.guid == guid)
            return a.points;
    return {};
}

int Viewport::draftingCount() const
{
    int n = 0;
    for (const Annotation& a : m_annotationData)
        n += a.isDrafting() && m_annotations.contains(a.guid);
    return n;
}

void Viewport::setAnnotations(const QVector<Annotation>& annotations, double z, const gp_Trsf& plane)
{
    m_annotationData = annotations;
    m_annotationZ = z;
    m_annotationPlane = plane;
    displayAnnotations();
}

void Viewport::displayAnnotations()
{
    for (const auto& prs : std::as_const(m_annotations))
        m_context->Remove(prs, false);
    m_annotations.clear();
    // Section and elevation markers are plan symbols, as in Archicad: not in the 3D view.
    for (const QVector<Annotation>* list : {&m_annotationData, &m_markerData}) {
        if (list == &m_markerData && !m_planView)
            continue;
        const Graphics& g = m_scene->graphics;
        for (const Annotation& a : *list) {
            if (m_scene->layerHidden.contains(a.guid) || g.isHidden(a.guid))
                continue;
            if ((a.isDrafting() || a.symbol) && !m_planView && !m_sketchView)
                continue; // D84, D87: 2D drafting and symbols belong to the plan or a sketch
            // D73: text, dimensions, marks and leaders take their pen (or the annotations kind's pen).
            std::optional<std::pair<Quantity_Color, float>> ink;
            const bool ownColours = a.kind == QLatin1String("room") || a.kind == QLatin1String("section")
                || a.kind == QLatin1String("elevation");
            if (!ownColours && !g.isEmpty()) {
                const LineStyle pen = g.pen(a.pen > 0 ? a.pen : g.annotationPen());
                ink = std::make_pair(Quantity_Color(pen.color.redF(), pen.color.greenF(), pen.color.blueF(), Quantity_TOC_sRGB),
                    Graphics::pixels(pen.weight, m_scene->trueWeights));
            }
            std::optional<Quantity_Color> background;
            if (a.backgroundPen > 0 && !g.isEmpty()) {
                const QColor c = g.pen(a.backgroundPen).color;
                background = Quantity_Color(c.redF(), c.greenF(), c.blueF(), Quantity_TOC_sRGB);
            } else if (a.backgroundPen > 0) {
                background = Quantity_Color(Quantity_NOC_WHITE);
            }
            std::optional<Quantity_Color> outline; // D92: a fill's own outline pen
            if (a.outlinePen > 0 && !g.isEmpty()) {
                const LineStyle op = g.pen(a.outlinePen);
                outline = Quantity_Color(op.color.redF(), op.color.greenF(), op.color.blueF(), Quantity_TOC_sRGB);
            }
            Handle(AnnotationPrs) prs = new AnnotationPrs(a, m_annotationZ + 0.02, ink, background, outline,
                                                            m_annotationPlane);
            m_context->Display(prs, 0, m_scene->layerLocked.contains(a.guid) ? -1 : 0, false);
            keepHere(prs);
            m_annotations.insert(a.guid, prs);
        }
    }
    update();
}

QStringList Viewport::annotationGuidsAt(const QPointF& widgetPos)
{
    QStringList out;
    if (!ensureWindow())
        return out;
    const NCollection_Vec2<int> px = toPixels(widgetPos);
    m_context->MoveTo(px.x(), px.y(), m_view, false);
    for (m_context->InitDetected(); m_context->MoreDetected(); m_context->NextDetected()) {
        Handle(AnnotationOwner) note = Handle(AnnotationOwner)::DownCast(m_context->DetectedCurrentOwner());
        if (note.IsNull())
            continue;
        const QString guid = note->guid();
        if (!out.contains(guid) && !isLocked(guid))
            out << guid;
    }
    return out;
}

void Viewport::setDrawingMarkers(const QVector<Annotation>& markers, double z)
{
    m_markerData = markers;
    m_annotationZ = z;
    displayAnnotations();
}

int Viewport::annotationCount() const
{
    int n = 0;
    for (const Annotation& a : m_annotationData)
        n += m_annotations.contains(a.guid);
    return n;
}

int Viewport::markerCount() const
{
    int n = 0;
    for (const Annotation& a : m_markerData)
        n += m_annotations.contains(a.guid);
    return n;
}

QStringList Viewport::annotationGuids() const
{
    QStringList out;
    for (const Annotation& a : m_annotationData)
        if (m_annotations.contains(a.guid))
            out << a.guid;
    return out;
}

QStringList Viewport::annotationTexts() const
{
    QStringList out;
    for (const Annotation& a : m_annotationData)
        if (m_annotations.contains(a.guid))
            out << a.text;
    return out;
}

void Viewport::setGridLines(const QVector<GridLine>& lines, double z)
{
    if (!m_grid.IsNull()) {
        m_context->Remove(m_grid, false);
        m_grid.Nullify();
    }
    m_gridLineCount = int(lines.size());
    if (!lines.isEmpty()) {
        m_grid = new GridLinesPrs(lines, z);
        m_context->Display(m_grid, 0, -1, false);
        keepHere(m_grid);
    }
    update();
}

void Viewport::setPreviewBoxes(const QVector<PreviewBox>& boxes)
{
    if (!m_preview.IsNull()) {
        m_context->Remove(m_preview, false);
        m_preview.Nullify();
    }
    MeshChunk c;
    c.voff.push_back(0);
    c.toff.push_back(0);
    for (const PreviewBox& box : boxes) {
        const QPointF a = box.a, b = box.b;
        const double len = std::hypot(b.x() - a.x(), b.y() - a.y());
        if (len <= 1e-6 || box.width <= 0 || box.z1 <= box.z0)
            continue;
        const QPointF n(-(b.y() - a.y()) / len * box.width / 2, (b.x() - a.x()) / len * box.width / 2);
        const QPointF corners[4] = {a - n, b - n, b + n, a + n};
        const uint32_t base = uint32_t(c.verts.size() / 3);
        for (double z : {box.z0, box.z1})
            for (const QPointF& p : corners)
                c.verts.insert(c.verts.end(), {float(p.x()), float(p.y()), float(z)});
        // 12 triangles: bottom, top, 4 sides (8 corners: 0-3 bottom, 4-7 top).
        for (uint32_t t : {0u, 2u, 1u, 0u, 3u, 2u, 4u, 5u, 6u, 4u, 6u, 7u, 0u, 1u, 5u, 0u, 5u, 4u,
                 1u, 2u, 6u, 1u, 6u, 5u, 2u, 3u, 7u, 2u, 7u, 6u, 3u, 0u, 4u, 3u, 4u, 7u})
            c.tris.push_back(base + t);
    }
    if (!c.tris.empty()) {
        c.guids << QStringLiteral("preview");
        c.types << QStringLiteral("IfcWall");
        c.voff.push_back(uint32_t(c.verts.size() / 3));
        c.toff.push_back(uint32_t(c.tris.size() / 3));
        m_preview = new ElementBatch(std::move(c));
        m_preview->setShowEdges(false);
        m_preview->SetZLayer(Graphic3d_ZLayerId_Top);
        m_context->Display(m_preview, 0, -1, false); // shown, never selectable
        keepHere(m_preview);
    }
    update();
}

void Viewport::setModelLines(const QVector<QVector<gp_Pnt>>& lines)
{
    if (m_context.IsNull()) {
        m_modelLineCount = int(lines.size());
        return;
    }
    if (!m_modelLines.IsNull()) {
        m_context->Remove(m_modelLines, false);
        m_modelLines.Nullify();
    }
    m_modelLineCount = int(lines.size());
    BRep_Builder builder;
    TopoDS_Compound compound;
    builder.MakeCompound(compound);
    int edges = 0;
    for (const auto& line : lines) {
        for (int i = 1; i < line.size(); ++i) {
            if (line.at(i - 1).Distance(line.at(i)) < 1e-9)
                continue;
            BRepBuilderAPI_MakeEdge make(line.at(i - 1), line.at(i));
            if (make.IsDone()) {
                builder.Add(compound, make.Edge());
                ++edges;
            }
        }
    }
    if (edges > 0) {
        Handle(AIS_Shape) shape = new AIS_Shape(compound);
        shape->SetColor(Quantity_Color(0.1, 0.1, 0.12, Quantity_TOC_RGB));
        shape->SetWidth(2.0);
        shape->SetDisplayMode(AIS_WireFrame);
        m_modelLines = shape;
        m_context->Display(m_modelLines, 0, -1, false); // shown, never selectable
        keepHere(m_modelLines);
    }
    update();
}

void Viewport::setToolOverlay(const Handle(AIS_InteractiveObject)& overlay)
{
    if (!m_toolOverlay.IsNull())
        m_context->Remove(m_toolOverlay, false);
    m_toolOverlay = overlay;
    if (!m_toolOverlay.IsNull()) {
        m_context->Display(m_toolOverlay, 0, -1, false); // shown, never selectable
        keepHere(m_toolOverlay);
    }
    update();
}

void Viewport::setDiagramOverlay(const Handle(AIS_InteractiveObject)& overlay)
{
    if (!m_diagramOverlay.IsNull())
        m_context->Remove(m_diagramOverlay, false);
    m_diagramOverlay = overlay;
    if (!m_diagramOverlay.IsNull()) {
        m_context->Display(m_diagramOverlay, 0, -1, false);
        keepHere(m_diagramOverlay);
    }
    update();
}

bool Viewport::surfacePointAt(const QPointF& widgetPos, gp_Pnt* out)
{
    if (!ensureWindow())
        return false;
    const NCollection_Vec2<int> px = toPixels(widgetPos);
    const Handle(SelectMgr_ViewerSelector)& selector = m_context->MainSelector();
    selector->Pick(px.x(), px.y(), m_view); // no hover highlight while drawing
    for (int i = 1; i <= selector->NbPicked(); ++i) {
        if (Handle(ElementOwner)::DownCast(selector->Picked(i)).IsNull())
            continue; // the view cube, notes, markers: not a surface to measure
        *out = selector->PickedPoint(i);
        return true;
    }
    return false;
}

void Viewport::keyPressEvent(QKeyEvent* e)
{
    if (m_walk) {
        if (e->key() == Qt::Key_Escape) {
            setWalkMode(false);
            return;
        }
        if (QStringLiteral("WASDQE").contains(e->text().toUpper())
            || e->key() == Qt::Key_Up || e->key() == Qt::Key_Down || e->key() == Qt::Key_Left
            || e->key() == Qt::Key_Right || e->key() == Qt::Key_PageUp || e->key() == Qt::Key_PageDown) {
            m_walkKeys.insert(e->key());
            return;
        }
    }
    if (m_facePickMode && e->key() == Qt::Key_Escape) {
        emit drawingEnded();
        return;
    }
    if (m_drawingMode) {
        if (e->key() == Qt::Key_Escape) {
            emit drawingEnded();
            return;
        }
        if (e->key() == Qt::Key_Return || e->key() == Qt::Key_Enter) {
            emit drawingConfirmed();
            return;
        }
        const QString text = e->text();
        if (!text.isEmpty() && (text.at(0).isDigit() || text == QLatin1String(".") || text == QLatin1String(","))) {
            emit lengthKeyTyped(text);
            return;
        }
    } else if (!(e->modifiers() & (Qt::ControlModifier | Qt::AltModifier))
        && (e->key() == Qt::Key_Left || e->key() == Qt::Key_Right || e->key() == Qt::Key_Up || e->key() == Qt::Key_Down)) {
        const int dx = e->key() == Qt::Key_Left ? -1 : e->key() == Qt::Key_Right ? 1 : 0;
        const int dy = e->key() == Qt::Key_Down ? -1 : e->key() == Qt::Key_Up ? 1 : 0;
        emit nudgeRequested(dx, dy, e->modifiers() & Qt::ShiftModifier);
        return;
    } else if (e->key() == Qt::Key_Tab || e->key() == Qt::Key_Backtab) { // D89: Tab cycling
        cycleNext(m_pointer, e->key() == Qt::Key_Backtab || (e->modifiers() & Qt::ShiftModifier));
        return;
    } else if (e->key() == Qt::Key_Escape && !m_cycleGuid.isEmpty()) {
        m_cycleGuid.clear();
        m_cycleList.clear();
        m_context->ClearDetected(false);
        update();
        return;
    }
    QWidget::keyPressEvent(e);
}

void Viewport::keyReleaseEvent(QKeyEvent* e)
{
    if (m_walk) {
        m_walkKeys.remove(e->key());
        return;
    }
    QWidget::keyReleaseEvent(e);
}

void Viewport::leaveEvent(QEvent* e)
{
    m_hoverTimer->stop();
    emit hovered(QString(), QPoint());
    QWidget::leaveEvent(e);
}

void Viewport::mouseDoubleClickEvent(QMouseEvent* e)
{
    if (e->button() == Qt::LeftButton && viewCubeShown()
        && (homeButtonRect().contains(e->position().toPoint()) || viewCubeRect().contains(e->position().toPoint()))) {
        mousePressEvent(e); // a second click on the cube is a click, never an element's double click
        return;
    }
    if (m_drawingMode && e->button() == Qt::LeftButton) {
        emit drawingConfirmed();
        return;
    }
    if (e->button() == Qt::LeftButton && ensureWindow()) {
        const NCollection_Vec2<int> at = toPixels(e->position());
        m_context->MoveTo(at.x(), at.y(), m_view, false);
        QString guid;
        if (Handle(ElementOwner) owner = Handle(ElementOwner)::DownCast(m_context->DetectedOwner()); !owner.IsNull())
            guid = owner->batch()->guid(owner->index());
        else if (Handle(AnnotationOwner) note = Handle(AnnotationOwner)::DownCast(m_context->DetectedOwner()); !note.IsNull())
            guid = note->guid();
        if (!guid.isEmpty()) {
            emit elementDoubleClicked(guid);
            return;
        }
    }
    QWidget::mouseDoubleClickEvent(e);
}

void Viewport::mousePressEvent(QMouseEvent* e)
{
    if (m_walk && (e->button() == Qt::LeftButton || e->button() == Qt::RightButton)) {
        m_walkLooking = true;
        m_walkLookPos = e->position();
        return;
    }
    AbortViewAnimation(); // any click stops a preset turn where it is
    // D76: the view cube and home button take left clicks before tools and selection.
    if (e->button() == Qt::LeftButton && viewCubeShown()) {
        const QPoint at = e->position().toPoint();
        if (homeButtonRect().contains(at) || viewCubeRect().contains(at)) {
            m_cubePress = homeButtonRect().contains(at) ? CubePress::Home : CubePress::Cube;
            m_cubePressPos = e->position();
            m_cubeDragging = false;
            return;
        }
    }
    if (cycleClick(e))
        return; // D89: the element Tab highlighted
    if (m_facePickMode && e->button() == Qt::RightButton) {
        emit drawingEnded();
        return;
    }
    if (m_facePickMode && e->button() == Qt::LeftButton) { // D95: the plane of the clicked face
        gp_Pnt point;
        gp_Dir normal;
        QString guid;
        if (facePlaneAt(e->position(), &point, &normal, &guid)) {
            emit facePicked(point.X(), point.Y(), point.Z(), normal.X(), normal.Y(), normal.Z());
            emit facePickedOn(guid, point.X(), point.Y(), point.Z(), normal.X(), normal.Y(), normal.Z());
        }
        return;
    }
    if (!m_drawingMode && e->button() == Qt::LeftButton && cutPlaneHandleAt(e->position())) {
        m_cutDragCandidate = true;
        m_cutDragging = false;
        m_cutDragPress = e->position();
        QPointF centre, tip;
        Handle(CutPlaneOverlay) overlay = Handle(CutPlaneOverlay)::DownCast(m_cutOverlay);
        if (!overlay.IsNull() && worldToWidget(overlay->centre(), &centre)
            && worldToWidget(overlay->handleTip(), &tip))
            m_cutDragScreenDir = tip - centre;
        else
            m_cutDragScreenDir = QPointF(0, -1);
        emit cutPlaneDragStarted();
        return;
    }
    if (m_drawingMode && (e->button() == Qt::LeftButton || e->button() == Qt::RightButton)) {
        if (e->button() == Qt::RightButton) {
            if (m_rightClickMenu)
                emit drawingContextRequested(e->globalPosition().toPoint());
            else
                emit drawingEnded();
            return;
        }
        QPointF p;
        double tolerance = 0;
        if (workPoint(e->position(), &p, &tolerance))
            emit workPointClicked(p, tolerance, e->modifiers());
        return; // drawing clicks never reach selection
    }
    if (e->button() == Qt::RightButton) { // a context menu on release, unless the mouse moved
        m_rightPress = true;
        m_rightPressPos = e->position();
    }
    // OCCT expects the button that changed (it keeps the set of held buttons itself).
    if (e->button() == Qt::LeftButton && !(e->modifiers() & (Qt::ShiftModifier | Qt::AltModifier))) {
        // Pressing on an element that is already selected may start a drag-move.
        const NCollection_Vec2<int> px = toPixels(e->position());
        const QString guid = pickAt(px.x(), px.y());
        QPointF start;
        double tolerance = 0;
        if (!guid.isEmpty() && selectedGuids().contains(guid) && workPoint(e->position(), &start, &tolerance)) {
            m_dragCandidate = true;
            m_dragging = false;
            m_dragPressPos = e->position();
            m_dragStart = start;
            return;
        }
    }
    if (PressMouseButton(toPixels(e->position()), toButtons(e->button()), toFlags(e->modifiers()), false))
        update();
}

void Viewport::mouseReleaseEvent(QMouseEvent* e)
{
    if (m_walk && m_walkLooking) {
        m_walkLooking = false;
        return;
    }
    if (m_cycleClick && e->button() == Qt::LeftButton) {
        m_cycleClick = false;
        return;
    }
    if (m_cubePress != CubePress::None && e->button() == Qt::LeftButton) {
        const CubePress press = std::exchange(m_cubePress, CubePress::None);
        V3d_TypeOfOrientation orientation = HomeOrientation;
        if (press == CubePress::Home && homeButtonRect().contains(e->position().toPoint()))
            homeView();
        else if (press == CubePress::Cube && !m_cubeDragging && viewCubeOrientationAt(e->position(), &orientation))
            setStandardView(orientation);
        m_cubeDragging = false;
        return;
    }
    if (m_cutDragCandidate && e->button() == Qt::LeftButton) {
        m_cutDragCandidate = m_cutDragging = false;
        emit cutPlaneDragFinished();
        return;
    }
    if (m_dragCandidate && e->button() == Qt::LeftButton) {
        QPointF p;
        double tolerance = 0;
        const bool moved = m_dragging && workPoint(e->position(), &p, &tolerance);
        m_dragCandidate = m_dragging = false;
        if (moved) {
            emit dragReleased(m_dragStart, p, tolerance, e->modifiers());
        } else { // a plain click on a selected element: select just it, like any click
            const NCollection_Vec2<int> px = toPixels(e->position());
            selectGuids({pickAt(px.x(), px.y())});
            emit selectionChanged(selectedGuids());
        }
        return;
    }
    if (m_drawingMode && (e->button() == Qt::LeftButton || e->button() == Qt::RightButton))
        return;
    if (e->button() == Qt::RightButton && std::exchange(m_rightPress, false)
        && (e->position() - m_rightPressPos).manhattanLength() <= 6) {
        const NCollection_Vec2<int> px = toPixels(e->position());
        const QString guid = pickAt(px.x(), px.y());
        ReleaseMouseButton(toPixels(e->position()), toButtons(e->button()), toFlags(e->modifiers()), false);
        emit contextMenuRequested(e->globalPosition().toPoint(), guid);
        return;
    }
    // The released button, not the ones still held: passing the held set kept pan/orbit running
    // after release until a modifier key changed (owner bug report).
    if (ReleaseMouseButton(toPixels(e->position()), toButtons(e->button()), toFlags(e->modifiers()), false))
        update();
}

void Viewport::mouseMoveEvent(QMouseEvent* e)
{
    if (m_walk && m_walkLooking) {
        const QPointF d = e->position() - m_walkLookPos;
        m_walkLookPos = e->position();
        walkLook(d.x(), d.y());
        return;
    }
    m_pointer = e->position();
    if (!m_cycleGuid.isEmpty() && (e->position() - m_cyclePos).manhattanLength() > 4) { // D89: left the spot
        m_cycleGuid.clear();
        m_cycleList.clear();
    }
    if (m_cubePress != CubePress::None) {
        if (!(e->buttons() & Qt::LeftButton)) {
            m_cubePress = CubePress::None; // the release went elsewhere
        } else {
            // Dragging the cube orbits the view (Revit); the home button just waits for the release.
            const QPointF d = e->position() - m_cubePressPos;
            if (m_cubePress == CubePress::Cube && (m_cubeDragging || d.manhattanLength() >= 4)) {
                m_cubeDragging = true;
                m_cubePressPos = e->position();
                orbitBy(d.x(), d.y());
            }
            return;
        }
    }
    if (m_cutDragCandidate) {
        if (!m_cutDragging && (e->position() - m_cutDragPress).manhattanLength() < 3)
            return;
        m_cutDragging = true;
        const QPointF d = e->position() - m_cutDragPress;
        const double len2 = m_cutDragScreenDir.x() * m_cutDragScreenDir.x()
            + m_cutDragScreenDir.y() * m_cutDragScreenDir.y();
        if (len2 > 1e-9)
            emit cutPlaneDragged((d.x() * m_cutDragScreenDir.x() + d.y() * m_cutDragScreenDir.y()) / len2);
        return;
    }
    if (m_dragCandidate) {
        if (!m_dragging && (e->position() - m_dragPressPos).manhattanLength() < 5)
            return; // not a drag yet
        m_dragging = true;
        QPointF p;
        double tolerance = 0;
        if (workPoint(e->position(), &p, &tolerance))
            emit dragMoved(m_dragStart, p, tolerance, e->modifiers());
        return;
    }
    if (!m_drawingMode && e->buttons() == Qt::NoButton) { // rest the mouse on an element for a hint
        m_hoverPos = e->position();
        m_hoverTimer->start();
    } else {
        m_hoverTimer->stop();
    }
    if (m_drawingMode) {
        QPointF p;
        double tolerance = 0;
        if (workPoint(e->position(), &p, &tolerance))
            emit workPointMoved(p, tolerance, e->modifiers());
        if (!(e->buttons() & Qt::MiddleButton))
            return; // no hover highlighting while drawing; middle-button navigation still works
    }
    if (UpdateMousePosition(toPixels(e->position()), toButtons(e->buttons()), toFlags(e->modifiers()), false))
        update();
}

void Viewport::wheelEvent(QWheelEvent* e)
{
    AbortViewAnimation();
    if (touchpadScroll(e)) // D89: two-finger scroll pans
        return;
    m_lastScroll = ScrollAction::Zoom;
    if (m_view->Window().IsNull()) { // headless: no redraw would apply the controller's zoom
        const QPoint d = e->angleDelta().isNull() ? e->pixelDelta() : e->angleDelta() / 8;
        zoomByFactor(std::pow(1.1, (d.y() != 0 ? d.y() : d.x()) / 15.0), e->position());
        return;
    }
    if (UpdateZoom(Aspect_ScrollDelta(toPixels(e->position()), e->angleDelta().y() / 8.0)))
        update();
}

void Viewport::OnSelectionChanged(const Handle(AIS_InteractiveContext)&, const Handle(V3d_View)&)
{
    if (!m_scene->quietSelection)
        emit selectionChanged(selectedGuids());
}

void Viewport::addBatch(const Handle(ElementBatch)& batch)
{
    const int b = int(m_scene->batches.size());
    m_scene->batches.push_back(batch);
    for (int i = 0; i < batch->elementCount(); ++i)
        m_scene->locate.insert(batch->guid(i), Scene::Loc{b, i});
    applyColors(batch);
    applyLayerState(batch);
    applyGraphics(batch);
    batch->setIdBase(m_scene->nextIdBase);
    m_scene->idBases.push_back(m_scene->nextIdBase);
    m_scene->nextIdBase += batch->elementCount();
    const int mode = m_scene->displayMode();
    batch->SetDisplayMode(mode); // the object's own mode, so later redisplays keep it
    m_context->Display(batch, mode, 0, false);
    m_scene->elementsChanged(); // every view with a plan cut rebuilds its poché, and repaints
}

void Viewport::setLinesOnly(bool on)
{
    m_scene->linesOnly = on;
    applyDisplayMode();
}

void Viewport::setWhiteModel(bool on)
{
    m_scene->whiteModel = on;
    applyDisplayMode();
}

void Viewport::setSketch(bool on) // D206
{
    m_scene->sketch = on;
    applyDisplayMode();
}

void Viewport::setXray(bool on) // D206
{
    m_scene->xray = on;
    applyDisplayMode();
}

void Viewport::applyDisplayMode()
{
    const int mode = m_scene->displayMode();
    static const Quantity_Color paper(0.97, 0.96, 0.92, Quantity_TOC_RGB);
    static const Quantity_Color normal(0.93, 0.94, 0.95, Quantity_TOC_RGB);
    if (!m_view.IsNull())
        m_view->SetBackgroundColor(m_scene->sketch ? paper : normal);
    for (const auto& b : m_scene->batches) {
        b->setXray(m_scene->xray);
        b->SetDisplayMode(mode);
        m_context->SetDisplayMode(b, mode, false);
    }
    m_scene->changed();
}

void Viewport::clear()
{
    for (const auto& prs : std::as_const(m_annotations))
        m_context->Remove(prs, false);
    m_annotations.clear();
    m_annotationData.clear();
    m_markerData.clear();
    m_context->RemoveAll(false);
    m_scene->batches.clear();
    m_scene->locate.clear();
    m_scene->idBases.clear();
    m_grid.Nullify();
    m_gridLineCount = 0;
    m_underlays.clear(); // RemoveAll above took them
    m_sections.clear(); // RemoveAll above took them
    m_sectionElements = 0;
    m_sectionPlaneCount = 0;
    m_cutOverlay.Nullify();
    m_preview.Nullify();
    m_scene->nextIdBase = 0;
    m_scene->changed();
}

void Viewport::fitAll()
{
    if (!ensureWindow())
        return;
    m_view->FitAll(0.05, false);
    m_view->ZFitAll();
    m_fitScale = m_view->Scale();
    update();
}

void Viewport::fitModel()
{
    if (!ensureWindow())
        return;
    Bnd_Box box;
    for (const auto& b : m_scene->batches) {
        if (b->visibleBounds().IsVoid())
            continue;
        box.Add(b->visibleBounds());
    }
    if (box.IsVoid()) {
        fitAll();
        return;
    }
    m_view->FitAll(box, 0.04, false);
    m_view->ZFitAll();
    m_fitScale = m_view->Scale();
    update();
}

void Viewport::fitTo(const QStringList& guids)
{
    Bnd_Box box = boundsOf(guids);
    if (box.IsVoid() || !ensureWindow())
        return;
    box.Enlarge(0.5); // a little of what is around (metres)
    m_view->FitAll(box, 0.1, false);
    m_view->ZFitAll();
    update();
}

double Viewport::zoomPercent() const
{
    return m_fitScale > 0 ? 100.0 * m_view->Scale() / m_fitScale : 100.0;
}

QStringList Viewport::guids() const
{
    QStringList out;
    for (const auto& b : m_scene->batches)
        for (int i = 0; i < b->elementCount(); ++i)
            if (!b->isRetired(i))
                out << b->guid(i);
    return out;
}

void Viewport::applyColors(const Handle(ElementBatch)& batch) const
{
    for (int i = 0; i < batch->elementCount(); ++i) {
        const auto it = m_scene->colors.constFind(batch->guid(i));
        batch->setColorOverride(i, it == m_scene->colors.constEnd()
                ? std::nullopt
                : std::optional<Quantity_Color>(Quantity_Color(it->redF(), it->greenF(), it->blueF(), Quantity_TOC_sRGB)));
    }
}

void Viewport::setElementColors(const QHash<QString, QColor>& colors)
{
    std::set<int> touched; // only batches with a changed colour: playing the works (D411) colours a few each day
    const auto note = [&](const QString& guid) {
        if (const auto it = m_scene->locate.constFind(guid); it != m_scene->locate.constEnd())
            touched.insert(it->batch);
    };
    for (auto it = m_scene->colors.constBegin(); it != m_scene->colors.constEnd(); ++it)
        if (const auto now = colors.constFind(it.key()); now == colors.constEnd() || *now != *it)
            note(it.key());
    for (auto it = colors.constBegin(); it != colors.constEnd(); ++it)
        if (!m_scene->colors.contains(it.key()))
            note(it.key());
    m_scene->colors = colors;
    for (const int b : touched)
        applyColors(m_scene->batches[size_t(b)]);
    redisplay({touched.begin(), touched.end()});
}

bool Viewport::applyLayerState(const Handle(ElementBatch)& batch) const
{
    bool changed = false;
    for (int i = 0; i < batch->elementCount(); ++i) {
        const bool hidden = m_scene->layerHidden.contains(batch->guid(i));
        const bool locked = m_scene->layerLocked.contains(batch->guid(i));
        if (batch->isLayerHidden(i) == hidden && batch->isLocked(i) == locked)
            continue;
        batch->setLayerHidden(i, hidden);
        batch->setLocked(i, locked);
        changed = true;
    }
    return changed;
}

bool Viewport::applyGraphics(const Handle(ElementBatch)& batch) const
{
    const Graphics& g = m_scene->graphics;
    auto occ = [](const QColor& c) { return Quantity_Color(c.redF(), c.greenF(), c.blueF(), Quantity_TOC_sRGB); };
    auto sameLine = [](const std::optional<BatchLine>& a, const std::optional<BatchLine>& b) {
        return a.has_value() == b.has_value()
            && (!a || (a->color.IsEqual(b->color) && a->width == b->width && a->pattern == b->pattern));
    };
    auto sameColor = [](const std::optional<Quantity_Color>& a, const std::optional<Quantity_Color>& b) {
        return a.has_value() == b.has_value() && (!a || a->IsEqual(*b));
    };
    bool changed = false;
    for (int i = 0; i < batch->elementCount(); ++i) {
        const QString guid = batch->guid(i);
        const bool hidden = g.isHidden(guid);
        std::optional<BatchLine> line;
        std::optional<Quantity_Color> surface;
        double alpha = 0.0;
        if (const ElementStyle* s = g.styleOf(guid)) {
            line = BatchLine{occ(s->projection.color), Graphics::pixels(s->projection.weight, m_scene->trueWeights),
                Graphics::pattern(s->projection.dash)};
            if (s->surface)
                surface = occ(*s->surface);
            alpha = s->transparency.value_or(0.0);
        }
        if (batch->isGraphicsHidden(i) == hidden && sameLine(batch->lineStyle(i), line)
            && sameColor(batch->surface(i), surface) && batch->transparency(i) == alpha)
            continue;
        batch->setGraphicsHidden(i, hidden);
        batch->setLineStyle(i, line);
        batch->setSurface(i, surface, alpha);
        changed = true;
    }
    return changed;
}

void Viewport::setGraphics(const Graphics& graphics, bool trueWeights)
{
    m_scene->graphics = graphics;
    m_scene->trueWeights = trueWeights;
    for (const QString& g : selectedGuids()) // hidden elements can't stay selected
        if (graphics.isHidden(g)) {
            const auto it = m_scene->locate.constFind(g);
            if (it != m_scene->locate.constEnd())
                m_context->AddOrRemoveSelected(m_scene->batches[size_t(it->batch)]->owner(it->index), false);
        }
    std::vector<int> touched; // only batches whose styles changed: an edit mustn't redraw the whole model
    for (size_t b = 0; b < m_scene->batches.size(); ++b)
        if (applyGraphics(m_scene->batches[b]))
            touched.push_back(int(b));
    redisplay(touched); // also rebuilds every view's poché
    if (touched.empty())
        m_scene->elementsChanged(); // the poché's fills and lines may still have changed
    displayAnnotations();
}

bool Viewport::isElementHidden(const QString& guid) const
{
    const auto it = m_scene->locate.constFind(guid);
    return it != m_scene->locate.constEnd() && m_scene->batches[size_t(it->batch)]->isHidden(it->index);
}

void Viewport::setLayerState(const QSet<QString>& hiddenGuids, const QSet<QString>& lockedGuids)
{
    m_scene->layerHidden = hiddenGuids;
    m_scene->layerLocked = lockedGuids;
    // Hidden or locked elements can't stay selected.
    for (const QString& g : selectedGuids())
        if (hiddenGuids.contains(g) || lockedGuids.contains(g)) {
            const auto it = m_scene->locate.constFind(g);
            if (it != m_scene->locate.constEnd())
                m_context->AddOrRemoveSelected(m_scene->batches[size_t(it->batch)]->owner(it->index), false);
        }
    std::vector<int> touched;
    for (size_t b = 0; b < m_scene->batches.size(); ++b)
        if (applyLayerState(m_scene->batches[b])) // only batches whose layer state actually changed
            touched.push_back(int(b));
    redisplay(touched);
    displayAnnotations();
}

bool Viewport::isLocked(const QString& guid) const
{
    const auto it = m_scene->locate.constFind(guid);
    return it != m_scene->locate.constEnd() && m_scene->batches[size_t(it->batch)]->isLocked(it->index);
}

int Viewport::coloredCount() const
{
    int n = 0;
    for (auto it = m_scene->colors.constBegin(); it != m_scene->colors.constEnd(); ++it)
        n += m_scene->locate.contains(it.key()) ? 1 : 0;
    return n;
}

QString Viewport::typeOf(const QString& guid) const
{
    const auto it = m_scene->locate.constFind(guid);
    if (it == m_scene->locate.constEnd())
        return m_annotations.contains(guid) ? QStringLiteral("IfcAnnotation") : QString();
    return m_scene->batches[size_t(it->batch)]->type(it->index);
}

bool Viewport::retire(const QString& guid, std::vector<int>* touched)
{
    auto it = m_scene->locate.find(guid);
    if (it == m_scene->locate.end())
        return false;
    const auto& batch = m_scene->batches[size_t(it->batch)];
    Handle(ElementOwner) owner = batch->owner(it->index);
    const bool wasSelected = owner->IsSelected();
    if (wasSelected)
        m_context->AddOrRemoveSelected(owner, false);
    batch->retire(it->index);
    touched->push_back(it->batch);
    m_scene->locate.erase(it);
    return wasSelected;
}

void Viewport::replaceElements(const MeshChunk& chunk)
{
    if (chunk.elementCount() == 0)
        return;
    std::vector<int> touched;
    QStringList reselect;
    for (const QString& g : chunk.guids)
        if (retire(g, &touched))
            reselect << g;
    redisplay(touched);
    addBatch(new ElementBatch(chunk));
    for (const QString& g : reselect) {
        const Scene::Loc loc = m_scene->locate.value(g);
        m_context->AddOrRemoveSelected(m_scene->batches[size_t(loc.batch)]->owner(loc.index), false);
    }
    m_scene->changed();
}

void Viewport::removeElements(const QStringList& guids)
{
    std::vector<int> touched;
    for (const QString& g : guids)
        retire(g, &touched);
    redisplay(touched);
}

int Viewport::visibleElementCount() const
{
    int n = 0;
    for (const auto& b : m_scene->batches)
        n += b->visibleCount();
    return n;
}

qint64 Viewport::triangleCount() const
{
    qint64 n = 0;
    for (const auto& b : m_scene->batches)
        n += b->triangleCount();
    return n;
}

QStringList Viewport::selectedGuids() const
{
    QStringList out;
    for (m_context->InitSelected(); m_context->MoreSelected(); m_context->NextSelected()) {
        Handle(ElementOwner) owner = Handle(ElementOwner)::DownCast(m_context->SelectedOwner());
        if (!owner.IsNull())
            out << owner->batch()->guid(owner->index());
        else if (Handle(AnnotationOwner) note = Handle(AnnotationOwner)::DownCast(m_context->SelectedOwner()); !note.IsNull())
            out << note->guid();
    }
    return out;
}

void Viewport::selectGuids(const QStringList& guids)
{
    m_context->ClearSelected(false);
    std::vector<int> unhide;
    for (const QString& g : guids) {
        auto it = m_scene->locate.constFind(g);
        if (it == m_scene->locate.constEnd())
            continue;
        if (m_scene->batches[size_t(it->batch)]->isGraphicsHidden(it->index))
            continue; // hidden by the purpose (D73): selecting doesn't reveal it
        if (m_scene->batches[size_t(it->batch)]->isHidden(it->index)) { // selecting a hidden element reveals it
            m_scene->batches[size_t(it->batch)]->setHidden(it->index, false);
            unhide.push_back(it->batch);
        }
    }
    redisplay(unhide);
    for (const QString& g : guids) {
        auto it = m_scene->locate.constFind(g);
        if (it != m_scene->locate.constEnd()) {
            if (!m_scene->batches[size_t(it->batch)]->isGraphicsHidden(it->index))
                m_context->AddOrRemoveSelected(m_scene->batches[size_t(it->batch)]->owner(it->index), false);
        } else if (const auto note = m_annotations.constFind(g); note != m_annotations.constEnd()) {
            const Handle(SelectMgr_EntityOwner)& owner = Handle(AnnotationPrs)::DownCast(*note)->owner();
            if (!owner.IsNull())
                m_context->AddOrRemoveSelected(owner, false);
        }
    }
    m_context->UpdateCurrentViewer();
    m_scene->changed();
}

void Viewport::redisplay(const std::vector<int>& batches)
{
    std::set<int> unique(batches.begin(), batches.end());
    for (int b : unique) {
        m_context->Redisplay(m_scene->batches[size_t(b)], false, true);
        m_context->RecomputeSelectionOnly(m_scene->batches[size_t(b)]);
    }
    if (!unique.empty())
        m_scene->elementsChanged(); // every view with a plan cut rebuilds its poché, and repaints
}

void Viewport::setHidden(const QStringList& guids, bool hidden)
{
    std::vector<int> touched;
    for (const QString& g : guids) {
        auto it = m_scene->locate.constFind(g);
        if (it == m_scene->locate.constEnd())
            continue;
        const auto& batch = m_scene->batches[size_t(it->batch)];
        if (hidden) { // a hidden element can't stay selected; the rest of the selection stays
            Handle(ElementOwner) owner = batch->owner(it->index);
            if (owner->IsSelected())
                m_context->AddOrRemoveSelected(owner, false);
        }
        batch->setHidden(it->index, hidden);
        touched.push_back(it->batch);
    }
    redisplay(touched);
}

void Viewport::isolate(const QStringList& guids)
{
    QSet<QString> keep(guids.begin(), guids.end());
    m_context->ClearSelected(false);
    std::vector<int> touched;
    for (size_t b = 0; b < m_scene->batches.size(); ++b) {
        const auto& batch = m_scene->batches[b];
        bool changed = false;
        for (int i = 0; i < batch->elementCount(); ++i) {
            const bool hide = !keep.contains(batch->guid(i));
            if (batch->isHidden(i) != hide) {
                batch->setHidden(i, hide);
                changed = true;
            }
        }
        if (changed)
            touched.push_back(int(b));
    }
    redisplay(touched);
}

void Viewport::showAll()
{
    std::vector<int> touched;
    for (size_t b = 0; b < m_scene->batches.size(); ++b) {
        const auto& batch = m_scene->batches[b];
        if (batch->visibleCount() == batch->elementCount())
            continue;
        for (int i = 0; i < batch->elementCount(); ++i)
            batch->setHidden(i, false);
        touched.push_back(int(b));
    }
    redisplay(touched);
}

// Cuts belong to this view (D71): a plan tab's cut doesn't cut the 3D tab.
void Viewport::addClipPlanes(const std::vector<Handle(Graphic3d_ClipPlane)>& planes)
{
    for (const auto& plane : planes) {
        m_clipPlanes.push_back(plane);
        m_view->AddClipPlane(plane);
    }
    update();
}

void Viewport::clearClipPlanes()
{
    for (const auto& plane : m_clipPlanes)
        m_view->RemoveClipPlane(plane);
    m_clipPlanes.clear();
    update();
}

int Viewport::viewClipPlaneCount() const
{
    return m_view->ClipPlanes().IsNull() ? 0 : m_view->ClipPlanes()->Size();
}

int Viewport::clipPlaneLimit() const
{
    const Handle(Graphic3d_GraphicDriver)& driver = m_view->Viewer()->Driver();
    return driver.IsNull() ? 0 : driver->InquirePlaneLimit();
}

void Viewport::setCutPlaneOverlay(const std::optional<gp_Pln>& plane, double halfSize)
{
    if (!m_cutOverlay.IsNull()) {
        m_context->Remove(m_cutOverlay, false);
        m_cutOverlay.Nullify();
    }
    if (!plane) {
        update();
        return;
    }
    m_cutOverlayPlane = *plane;
    m_cutOverlayHalfSize = halfSize > 1e-6 ? halfSize : 1.0;
    // Centre the rectangle on the model, wherever it lies in the plane (the plane is unchanged).
    const Bnd_Box bounds = boundsOf({});
    if (!bounds.IsVoid()) {
        double x0, y0, z0, x1, y1, z1;
        bounds.Get(x0, y0, z0, x1, y1, z1);
        const gp_Pnt centre((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
        const gp_Dir n = plane->Axis().Direction();
        const double dist = gp_Vec(plane->Location(), centre).Dot(gp_Vec(n));
        m_cutOverlayPlane = gp_Pln(centre.Translated(gp_Vec(n) * -dist), n);
    }
    m_cutOverlay = new CutPlaneOverlay(m_cutOverlayPlane, m_cutOverlayHalfSize);
    m_context->Display(m_cutOverlay, 0, -1, false); // shown, never selectable
    keepHere(m_cutOverlay);
    update();
}

bool Viewport::worldToWidget(const gp_Pnt& point, QPointF* out) const
{
    if (m_view->Window().IsNull())
        return false;
    int x = 0, y = 0;
    m_view->Convert(point.X(), point.Y(), point.Z(), x, y);
    const double dpr = devicePixelRatioF();
    *out = QPointF(x / dpr, height() - y / dpr);
    return true;
}

namespace {

double pointSegmentDistance(const QPointF& p, const QPointF& a, const QPointF& b)
{
    const QPointF d = b - a;
    const double len2 = d.x() * d.x() + d.y() * d.y();
    if (len2 < 1e-9)
        return QLineF(p, a).length();
    double t = ((p.x() - a.x()) * d.x() + (p.y() - a.y()) * d.y()) / len2;
    t = std::clamp(t, 0.0, 1.0);
    return QLineF(p, a + d * t).length();
}

} // namespace

bool Viewport::cutPlaneHandleAt(const QPointF& widgetPos) const
{
    if (m_cutOverlay.IsNull())
        return false;
    Handle(CutPlaneOverlay) overlay = Handle(CutPlaneOverlay)::DownCast(m_cutOverlay);
    if (overlay.IsNull())
        return false;
    QPointF centre, tip;
    if (!worldToWidget(overlay->centre(), &centre) || !worldToWidget(overlay->handleTip(), &tip))
        return false;
    return pointSegmentDistance(widgetPos, centre, tip) <= 10.0 || QLineF(widgetPos, tip).length() <= 12.0;
}

void Viewport::setFacePickMode(bool on)
{
    m_facePickMode = on;
    setCursor(on ? Qt::CrossCursor : Qt::ArrowCursor);
}

bool Viewport::facePlaneAt(const QPointF& widgetPos, gp_Pnt* point, gp_Dir* normal, QString* guid)
{
    if (!ensureWindow())
        return false;
    const NCollection_Vec2<int> px = toPixels(widgetPos);
    const Handle(SelectMgr_ViewerSelector)& selector = m_context->MainSelector();
    selector->Pick(px.x(), px.y(), m_view);
    for (int i = 1; i <= selector->NbPicked(); ++i) {
        Handle(ElementOwner) owner = Handle(ElementOwner)::DownCast(selector->Picked(i));
        if (owner.IsNull() || !owner->batch())
            continue;
        const gp_Pnt picked = selector->PickedPoint(i);
        const kimbim::MeshChunk& c = owner->batch()->chunk();
        const size_t e = size_t(owner->index());
        gp_Dir bestNormal;
        double best = 1e30;
        const gp_Vec toEye(picked, m_view->Camera()->Eye());
        auto vtx = [&](uint32_t idx) {
            return gp_Pnt(c.verts[3 * size_t(idx)], c.verts[3 * size_t(idx) + 1], c.verts[3 * size_t(idx) + 2]);
        };
        for (uint32_t t = c.toff[e]; t < c.toff[e + 1]; ++t) {
            const gp_Pnt a = vtx(c.tris[3 * size_t(t)]), b = vtx(c.tris[3 * size_t(t) + 1]),
                         d = vtx(c.tris[3 * size_t(t) + 2]);
            const gp_Vec ab(a, b), ac(a, d);
            gp_Vec n = ab.Crossed(ac);
            if (n.Magnitude() < 1e-12)
                continue;
            n.Normalize();
            const double dist = std::abs(gp_Vec(a, picked).Dot(n));
            if (dist > 1e-3 || dist >= best)
                continue;
            // Barycentric coordinates of the picked point in the triangle.
            const gp_Vec v2(a, picked);
            const double d00 = ab.Dot(ab), d01 = ab.Dot(ac), d11 = ac.Dot(ac);
            const double d20 = v2.Dot(ab), d21 = v2.Dot(ac);
            const double den = d00 * d11 - d01 * d01;
            if (std::abs(den) < 1e-18)
                continue;
            const double w1 = (d11 * d20 - d01 * d21) / den;
            const double w2 = (d00 * d21 - d01 * d20) / den;
            const double w0 = 1.0 - w1 - w2;
            if (w0 < -1e-3 || w1 < -1e-3 || w2 < -1e-3)
                continue;
            best = dist;
            bestNormal = gp_Dir(n);
        }
        if (best > 1e29)
            continue;
        if (gp_Vec(bestNormal).Dot(toEye) > 0) // keep the side away from the camera
            bestNormal.Reverse();
        *point = picked;
        *normal = bestNormal;
        if (guid != nullptr && e < size_t(c.guids.size()))
            *guid = c.guids.at(int(e));
        return true;
    }
    return false;
}

// Overlays (grid, annotations, markers, poché, previews) belong to this view only.
void Viewport::keepHere(const Handle(AIS_InteractiveObject)& obj)
{
    if (obj.IsNull())
        return;
    for (auto it = m_scene->viewer()->DefinedViewIterator(); it.More(); it.Next())
        m_context->SetViewAffinity(obj, it.Value(), it.Value() == m_view);
}

void Viewport::keepOverlaysHere()
{
    keepHere(m_preview);
    keepHere(m_grid);
    keepHere(m_cutOverlay);
    for (const auto& s : std::as_const(m_sections))
        keepHere(s);
    keepHere(m_cube);
    keepHere(m_home);
    keepHere(m_northArrow);
    for (const auto& a : std::as_const(m_annotations))
        keepHere(a);
    for (const auto& u : std::as_const(m_underlays))
        keepHere(u.prs);
}

bool Viewport::showsOverlay(const Handle(AIS_InteractiveObject)& obj, const Handle(V3d_View)& view) const
{
    return !obj.IsNull() && !view.IsNull() && obj->ViewAffinity()->IsVisible(view->View()->Identification());
}

Bnd_Box Viewport::boundsOf(const QStringList& guids) const
{
    Bnd_Box box;
    if (guids.isEmpty()) {
        for (const auto& b : m_scene->batches)
            box.Add(b->visibleBounds());
        return box;
    }
    for (const QString& g : guids) {
        auto it = m_scene->locate.constFind(g);
        if (it != m_scene->locate.constEnd())
            box.Add(m_scene->batches[size_t(it->batch)]->elementBounds(it->index));
    }
    return box;
}

QStringList Viewport::elementsNear(const QStringList& guids, double gap) const
{
    std::vector<Bnd_Box> boxes;
    Bnd_Box all;
    for (const QString& g : guids) {
        const auto it = m_scene->locate.constFind(g);
        if (it == m_scene->locate.constEnd())
            continue;
        Bnd_Box b = m_scene->batches[size_t(it->batch)]->elementBounds(it->index);
        if (b.IsVoid())
            continue;
        b.Enlarge(gap);
        all.Add(b);
        boxes.push_back(b);
    }
    QStringList out;
    if (boxes.empty())
        return out;
    for (auto it = m_scene->locate.constBegin(); it != m_scene->locate.constEnd(); ++it) {
        const Bnd_Box b = m_scene->batches[size_t(it->batch)]->elementBounds(it->index);
        if (!b.IsVoid() && !all.IsOut(b) && std::any_of(boxes.begin(), boxes.end(), [&b](const Bnd_Box& x) { return !x.IsOut(b); }))
            out << it.key();
    }
    return out;
}

Bnd_Box Viewport::buildingBounds(const QStringList& guids) const
{
    // The elements' mesh boxes (exact: roofs and gables included, unlike the placements), less the
    // few far-flung ones a georeferenced model carries (site furniture, survey markers, an element
    // left at the project origin): keep the elements whose centre lies near the core of the others.
    std::vector<Bnd_Box> boxes;
    boxes.reserve(size_t(guids.size()));
    for (const QString& g : guids) {
        auto it = m_scene->locate.constFind(g);
        if (it == m_scene->locate.constEnd())
            continue;
        const Bnd_Box b = m_scene->batches[size_t(it->batch)]->elementBounds(it->index);
        if (!b.IsVoid())
            boxes.push_back(b);
    }
    Bnd_Box box;
    if (boxes.empty())
        return box;
    std::vector<double> cx, cy;
    cx.reserve(boxes.size());
    cy.reserve(boxes.size());
    for (const auto& b : boxes) {
        double x0, y0, z0, x1, y1, z1;
        b.Get(x0, y0, z0, x1, y1, z1);
        cx.push_back((x0 + x1) / 2);
        cy.push_back((y0 + y1) / 2);
    }
    auto quantile = [](std::vector<double> v, double q) {
        const size_t k = std::min(v.size() - 1, size_t(q * double(v.size() - 1) + 0.5));
        std::nth_element(v.begin(), v.begin() + std::ptrdiff_t(k), v.end());
        return v[k];
    };
    const double qx0 = quantile(cx, 0.05), qx1 = quantile(cx, 0.95);
    const double qy0 = quantile(cy, 0.05), qy1 = quantile(cy, 0.95);
    const double margin = std::max(15.0, 0.5 * std::max(qx1 - qx0, qy1 - qy0));
    for (size_t i = 0; i < boxes.size(); ++i)
        if (cx[i] >= qx0 - margin && cx[i] <= qx1 + margin && cy[i] >= qy0 - margin && cy[i] <= qy1 + margin)
            box.Add(boxes[i]);
    return box;
}

double Viewport::measureFps(int frames)
{
    if (!ensureWindow())
        return 0;
    Handle(Graphic3d_Camera) cam = m_view->Camera();
    const gp_Pnt center = cam->Center();
    const gp_Pnt eye = cam->Eye();
    const double dx = eye.X() - center.X(), dy = eye.Y() - center.Y(), dz = eye.Z() - center.Z();
    const double r = std::hypot(dx, dy), a0 = std::atan2(dy, dx);
    std::vector<double> ms;
    QElapsedTimer t;
    for (int i = 0; i < frames; ++i) {
        const double a = a0 + 2 * M_PI * i / std::max(frames, 1);
        cam->SetEye(gp_Pnt(center.X() + r * std::cos(a), center.Y() + r * std::sin(a), center.Z() + dz));
        t.start();
        m_view->Redraw();
        ms.push_back(double(t.nsecsElapsed()) / 1e6);
    }
    cam->SetEye(eye);
    m_view->Redraw();
    if (ms.empty())
        return 0;
    std::sort(ms.begin(), ms.end());
    const double median = ms[ms.size() / 2];
    return median > 0 ? 1000.0 / median : 0;
}

bool Viewport::dumpImage(const QString& path)
{
    if (!ensureWindow())
        return false;
    m_view->Redraw();
    return m_view->Dump(path.toUtf8().constData());
}

QImage Viewport::renderImage(int width, int height)
{
    if (width <= 0 || height <= 0 || !ensureWindow())
        return {};
    // The cube and its home button are the view's controls, not the model: left out of the picture
    // (they come back on the next paint). No hover highlight either.
    eraseViewCube();
    m_context->ClearDetected(false);
    Image_PixMap pixmap;
    V3d_ImageDumpOptions options;
    options.Width = width;
    options.Height = height;
    options.BufferType = Graphic3d_BT_RGB;
    options.ToAdjustAspect = true; // the camera keeps its framing at the image's proportions
    bool ok = false;
    try {
        ok = m_view->ToPixMap(pixmap, options);
    } catch (const Standard_Failure& e) {
        qWarning("NicBim: offscreen render failed: %s", e.what());
    }
    update();
    if (!ok || int(pixmap.SizeX()) != width || int(pixmap.SizeY()) != height)
        return {};
    QImage image(width, height, QImage::Format_RGB32);
    const Image_Format format = pixmap.Format();
    const bool bgr = format == Image_Format_BGR || format == Image_Format_BGR32 || format == Image_Format_BGRA;
    const bool known = bgr || format == Image_Format_RGB || format == Image_Format_RGB32 || format == Image_Format_RGBA;
    for (int y = 0; y < height; ++y) {
        QRgb* row = reinterpret_cast<QRgb*>(image.scanLine(y));
        for (int x = 0; x < width; ++x) {
            if (!known) { // any other buffer format: OCCT converts the pixel
                const Quantity_ColorRGBA c = pixmap.PixelColor(x, y);
                row[x] = qRgb(int(std::lround(c.GetRGB().Red() * 255)), int(std::lround(c.GetRGB().Green() * 255)),
                    int(std::lround(c.GetRGB().Blue() * 255)));
                continue;
            }
            // RawValue counts rows from the top whatever the memory order (see IdImage::at).
            const uint8_t* p = pixmap.RawValue(size_t(y), size_t(x));
            row[x] = bgr ? qRgb(p[2], p[1], p[0]) : qRgb(p[0], p[1], p[2]);
        }
    }
    return image;
}

QString Viewport::glRenderer() const
{
    if (m_view.IsNull())
        return {};
    const Handle(OpenGl_GraphicDriver) driver = Handle(OpenGl_GraphicDriver)::DownCast(m_view->Viewer()->Driver());
    if (driver.IsNull() || driver->GetSharedContext().IsNull())
        return {};
    return QString::fromUtf8(driver->GetSharedContext()->Vendor().ToCString());
}

/// Whether the driver can run OCCT's ray tracer: it needs bindless textures for the model's materials.
/// Apple's OpenGL (4.1) has no GL_ARB_bindless_texture, so ray tracing there loses every texture and the
/// path tracer comes out black; the studio profile below is the honest fallback on a Mac.
bool Viewport::rayTracingAvailable() const
{
    if (m_view.IsNull())
        return false;
    const Handle(OpenGl_GraphicDriver) driver = Handle(OpenGl_GraphicDriver)::DownCast(m_view->Viewer()->Driver());
    if (driver.IsNull() || driver->GetSharedContext().IsNull())
        return false;
    return driver->GetSharedContext()->CheckExtension("GL_ARB_bindless_texture");
}

QImage Viewport::renderPhoto(int width, int height, int depth, bool globalIllumination)
{
    if (width <= 0 || height <= 0 || !ensureWindow())
        return {};
    if (!rayTracingAvailable())
        return renderStudio(width, height);
    // OCCT's ray tracer: the app's materials, surfaces and lights, with ray-traced shadows,
    // reflections and adaptive anti-aliasing. With globalIllumination it becomes path tracing
    // (slower; filmic tone mapping). If the GPU/driver cannot run it, fall back to the ordinary
    // shaded render rather than returning nothing.
    const Graphic3d_RenderingParams previous = m_view->RenderingParams();
    Graphic3d_RenderingParams params = previous;
    params.Method = Graphic3d_RM_RAYTRACING;
    params.RaytracingDepth = std::max(globalIllumination ? 4 : 1, depth);
    params.IsShadowEnabled = true;
    params.IsReflectionEnabled = true;
    params.IsAntialiasingEnabled = true;
    params.IsGlobalIlluminationEnabled = globalIllumination;
    params.ToneMappingMethod = globalIllumination ? Graphic3d_ToneMappingMethod_Filmic
                                                  : Graphic3d_ToneMappingMethod_Disabled;
    params.RebuildRayTracingShaders = true;
    params.NbMsaaSamples = 0; // incompatible with ray tracing
    m_view->ChangeRenderingParams() = params;
    const QImage image = renderImage(width, height);
    m_view->ChangeRenderingParams() = previous;
    return image.isNull() ? renderImage(width, height) : image;
}

/// The GPU raster profile for a picture: the app's shaded materials with the sun's shadows, a soft sky
/// gradient, no editing aids (annotations, room labels, grid, cube) and 2x supersampling. It is what
/// "render" and "pathtrace" mean where the ray tracer cannot run, and it is fast (one frame).
namespace {
/// D422: an invisible object that only has bounds. In a photo every model batch is set "infinite" (it draws
/// and casts shadows, but no longer counts in the scene's bounds), and this box becomes the scene OCCT fits
/// the sun's shadow map to: the region round the camera's target, not a city context hundreds of metres
/// wide, which spread the shadow map's texels thin and left blotches on fins.
class ShadowBounds : public AIS_InteractiveObject
{
public:
    explicit ShadowBounds(const Bnd_Box& box) : m_box(box) {}

private:
    void Compute(const Handle(PrsMgr_PresentationManager)&, const Handle(Prs3d_Presentation)& prs, const Standard_Integer) override
    {
        if (m_box.IsVoid())
            return;
        double x0, y0, z0, x1, y1, z1;
        m_box.Get(x0, y0, z0, x1, y1, z1);
        Handle(Graphic3d_Group) group = prs->NewGroup();
        group->SetMinMaxValues(float(x0), float(y0), float(z0), float(x1), float(y1), float(z1));
    }
    void ComputeSelection(const Handle(SelectMgr_Selection)&, const Standard_Integer) override {}
    Bnd_Box m_box;
};
} // namespace

QImage Viewport::renderStudio(int width, int height)
{
    const Graphic3d_RenderingParams previous = m_view->RenderingParams();
    const Quantity_Color background = m_view->BackgroundColor();
    const bool shadows = m_scene->shadows();
    const int viewId = m_view->View()->Identification();
    // Everything that is not an element (annotations, room labels, markers, the grid, the cube) is an
    // editing aid: set aside for this view while the picture is taken, as renderIds does.
    NCollection_List<Handle(AIS_InteractiveObject)> shown;
    m_context->DisplayedObjects(shown);
    std::vector<Handle(AIS_InteractiveObject)> setAside;
    for (const Handle(AIS_InteractiveObject)& o : shown) {
        if (!Handle(ElementBatch)::DownCast(o).IsNull())
            continue;
        if (!o->ViewAffinity().IsNull() && !o->ViewAffinity()->IsVisible(viewId))
            continue;
        m_context->SetViewAffinity(o, m_view, false);
        setAside.push_back(o);
    }
    m_context->ClearDetected(false);
    m_scene->setShadows(true);
    m_scene->setPhotoLighting(true); // D422
    // D422: physically based materials under a sky dome where the GPU can shade them (PBR), and no
    // element outlines: a picture shows surfaces, not the lines drawn to read the model on screen.
    const Handle(OpenGl_GraphicDriver) glDriver = Handle(OpenGl_GraphicDriver)::DownCast(m_view->Viewer()->Driver());
    // PBR under a sky dome where the GPU shades it. Off on Apple: OCCT's environment baking shader is GLSL
    // 1.30, which macOS OpenGL refuses, and the renderer crashes; KIMBIM_PHOTO_PBR=1 forces it, =0 turns it off.
#ifdef __APPLE__
    const bool pbrDefault = false;
#else
    const bool pbrDefault = true;
#endif
    const QString pbrEnv = qEnvironmentVariable("KIMBIM_PHOTO_PBR");
    const bool pbr = (pbrEnv.isEmpty() ? pbrDefault : pbrEnv == QLatin1String("1")) && !glDriver.IsNull()
        && !glDriver->GetSharedContext().IsNull() && glDriver->GetSharedContext()->HasPBR();
    ElementBatch::setPhoto(true, pbr);
    std::vector<Handle(ElementBatch)> outlined;
    for (const Handle(ElementBatch)& batch : m_scene->batches) {
        if (batch.IsNull())
            continue;
        const bool hadEdges = batch->showEdges();
        batch->setShowEdges(false);
        m_context->Redisplay(batch, false);
        if (hadEdges)
            outlined.push_back(batch);
    }
    // D422: the shadow map fitted to the region round the camera's target (see ShadowBounds)
    std::vector<Handle(ElementBatch)> madeInfinite;
    Handle(ShadowBounds) anchor;
    {
        const Handle(Graphic3d_Camera)& cam = m_view->Camera();
        const gp_Pnt c = cam->Center();
        const double r = std::clamp(cam->Distance() * 1.4, 60.0, 260.0);
        Bnd_Box roi;
        roi.Update(c.X() - r, c.Y() - r, c.Z() - std::min(r, 40.0), c.X() + r, c.Y() + r, c.Z() + std::min(r, 60.0));
        for (const Handle(ElementBatch)& batch : m_scene->batches) {
            if (batch.IsNull() || batch->IsInfinite())
                continue;
            batch->SetInfiniteState(true);
            madeInfinite.push_back(batch);
        }
        anchor = new ShadowBounds(roi);
        m_context->Display(anchor, 0, -1, false);
    }
    Graphic3d_RenderingParams params = previous;
    params.Method = Graphic3d_RM_RASTERIZATION;
    params.IsShadowEnabled = true;
    // The shadow map covers the whole shown scene (a city context is hundreds of metres): 8192 texels keep
    // it near 10 cm a texel, where 4096 left blotches on fins and mullions (D422).
    params.ShadowMapResolution = 8192;
    params.ShadowMapBias = 0.0018f;
    params.NbMsaaSamples = 4;
    params.IsAntialiasingEnabled = true;
    m_view->ChangeRenderingParams() = params;
    if (pbr) { // the sky dome is the background and the light (image-based lighting) for the PBR materials
        const gp_Dir sun = m_scene->sunDirection();
        Aspect_SkydomeBackground sky(gp_Dir(-sun.X(), -sun.Y(), -sun.Z()), 0.15f, 0.0f, 0.12f, 512);
        m_view->SetBackgroundSkydome(sky, true);
        m_view->SetImageBasedLighting(true);
    } else {
        m_view->SetBgGradientColors(Quantity_Color(0.42, 0.60, 0.84, Quantity_TOC_RGB),
                                    Quantity_Color(0.88, 0.92, 0.96, Quantity_TOC_RGB),
                                    Aspect_GradientFillMethod_Vertical, false);
    }
    const int factor = std::max(width, height) * 3 <= 8192 ? 3 : 2; // supersampling, within the GL limit
    const int w = std::min(width * factor, 8192);
    const int h = std::min(height * factor, 8192);
    QImage image = renderImage(w, h);
    m_view->ChangeRenderingParams() = previous;
    m_view->SetBackgroundColor(background);
    if (pbr) {
        m_view->SetImageBasedLighting(false);
        m_view->SetBackgroundCubeMap(Handle(Graphic3d_CubeMap)(), false);
    }
    ElementBatch::setPhoto(false);
    for (const Handle(ElementBatch)& batch : m_scene->batches) {
        if (!batch.IsNull() && std::find(outlined.begin(), outlined.end(), batch) == outlined.end())
            m_context->Redisplay(batch, false);   // its working materials back (the outlined ones below)
    }
    for (const Handle(ElementBatch)& batch : madeInfinite)
        batch->SetInfiniteState(false);
    if (!anchor.IsNull())
        m_context->Remove(anchor, false);
    for (const Handle(ElementBatch)& batch : outlined) {
        batch->setShowEdges(true);
        m_context->Redisplay(batch, false);
    }
    m_scene->setPhotoLighting(false);
    m_scene->setShadows(shadows);
    for (const auto& o : setAside)
        m_context->SetViewAffinity(o, m_view, true);
    m_context->HilightSelected(false);
    update();
    if (image.isNull())
        return renderImage(width, height);
    return image.scaled(width, height, Qt::IgnoreAspectRatio, Qt::SmoothTransformation);
}

QString Viewport::pickAt(int x, int y)
{
    if (!ensureWindow())
        return {};
    m_context->MoveTo(x, y, m_view, false);
    // The first element under the point; the view cube in front of it doesn't count (D76).
    for (m_context->InitDetected(); m_context->MoreDetected(); m_context->NextDetected()) {
        const Handle(SelectMgr_EntityOwner) detected = m_context->DetectedCurrentOwner();
        if (!Handle(AIS_ViewCubeOwner)::DownCast(detected).IsNull())
            continue;
        Handle(ElementOwner) owner = Handle(ElementOwner)::DownCast(detected);
        return owner.IsNull() ? QString() : owner->batch()->guid(owner->index());
    }
    return {};
}

bool Viewport::projectCenterOf(const QString& guid, int* x, int* y) const
{
    auto it = m_scene->locate.constFind(guid);
    if (it == m_scene->locate.constEnd() || m_view->Window().IsNull())
        return false;
    const Bnd_Box box = m_scene->batches[size_t(it->batch)]->elementBounds(it->index);
    if (box.IsVoid())
        return false;
    double x0, y0, z0, x1, y1, z1;
    box.Get(x0, y0, z0, x1, y1, z1);
    int px = 0, py = 0;
    m_view->Convert((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2, px, py);
    *x = px;
    *y = py;
    return true;
}

// D76: view cube, preset views and perspective.

void Viewport::ensureViewCube()
{
    if (m_planView || m_view->Window().IsNull())
        return;
    const double dpr = devicePixelRatioF();
    if (m_cube.IsNull() || std::abs(dpr - m_cubeDpr) > 1e-3) { // first paint, or moved to another screen
        for (const Handle(AIS_InteractiveObject)& o : {Handle(AIS_InteractiveObject)(m_cube), m_home})
            if (!o.IsNull())
                m_context->Remove(o, false);
        Handle(ViewCube) cube = new ViewCube(dpr);
        QPointer<Viewport> self(this);
        // A click OCCT hands to the cube (inside its own selection pass): turn after it.
        cube->onClick = [self](V3d_TypeOfOrientation o) {
            QMetaObject::invokeMethod(self, [self, o] { if (self) self->setStandardView(o); }, Qt::QueuedConnection);
        };
        m_cube = cube;
        m_home = makeHomeButton(dpr);
        m_cubeDpr = dpr;
    }
    if (!m_context->IsDisplayed(m_cube)) { // also after clear(), which empties the shared context
        m_context->Display(m_cube, 0, 0, false);
        keepHere(m_cube);
    }
    if (!m_context->IsDisplayed(m_home)) {
        m_context->Display(m_home, 0, -1, false);
        keepHere(m_home);
    }
}

void Viewport::eraseViewCube()
{
    for (const Handle(AIS_InteractiveObject)& o : {Handle(AIS_InteractiveObject)(m_cube), m_home})
        if (!o.IsNull() && m_context->IsDisplayed(o))
            m_context->Erase(o, false);
}

// D92: the plan view's north indicator (a preference; on once true north is set).
void Viewport::setNorthArrow(bool show, double degrees)
{
    m_northWanted = show;
    m_northDegrees = degrees;
    if (m_planView)
        ensureNorthArrow();
    else
        eraseNorthArrow();
    update();
}

void Viewport::ensureNorthArrow()
{
    if (!m_planView || !m_northWanted || m_view->Window().IsNull())
        return;
    const double dpr = devicePixelRatioF();
    if (m_northArrow.IsNull() || std::abs(dpr - m_northDpr) > 1e-3 || std::abs(m_northDegrees - m_northAngleShown) > 1e-9) {
        if (!m_northArrow.IsNull() && m_context->IsDisplayed(m_northArrow))
            m_context->Remove(m_northArrow, false);
        m_northArrow = makeNorthArrow(dpr, m_northDegrees);
        m_northDpr = dpr;
        m_northAngleShown = m_northDegrees;
    }
    if (!m_context->IsDisplayed(m_northArrow)) {
        m_context->Display(m_northArrow, 0, 0, false);
        keepHere(m_northArrow);
    }
}

void Viewport::eraseNorthArrow()
{
    if (!m_northArrow.IsNull() && m_context->IsDisplayed(m_northArrow))
        m_context->Erase(m_northArrow, false);
}

QRect Viewport::viewCubeRect() const
{
    return viewCubeShown() ? kimbim::viewCubeRect(size()) : QRect();
}

QRect Viewport::homeButtonRect() const
{
    return viewCubeShown() ? kimbim::homeButtonRect(size()) : QRect();
}

bool Viewport::viewCubeOrientationAt(const QPointF& pos, V3d_TypeOfOrientation* orientation)
{
    if (!viewCubeShown() || !ensureWindow() || m_cube.IsNull() || !m_context->IsDisplayed(m_cube))
        return false;
    const NCollection_Vec2<int> px = toPixels(pos);
    m_context->MoveTo(px.x(), px.y(), m_view, false);
    for (m_context->InitDetected(); m_context->MoreDetected(); m_context->NextDetected()) {
        Handle(AIS_ViewCubeOwner) owner = Handle(AIS_ViewCubeOwner)::DownCast(m_context->DetectedCurrentOwner());
        if (!owner.IsNull() && owner->Selectable() == m_cube) {
            *orientation = owner->MainOrientation();
            return true;
        }
    }
    return false;
}

void Viewport::handleViewRedraw(const Handle(AIS_InteractiveContext)& ctx, const Handle(V3d_View)& view)
{
#ifdef __APPLE__
    // renderOffscreen draws the frame after this: only move a running turn forward here, so the scene
    // is not drawn twice.
    Q_UNUSED(ctx);
    Q_UNUSED(view);
    if (isAnimating()) {
        m_animation->UpdateTimer();
        ResetPreviousMoveTo();
        setAskNextFrame();
    }
#else
    AIS_ViewController::handleViewRedraw(ctx, view);
#endif
    if (isAnimating() && m_animation->ElapsedTime() >= m_animation->OwnDuration()) {
        // The controller keeps replaying a finished animation: end it on its last camera.
        m_animation->Stop();
        if (!m_animation->CameraEnd().IsNull())
            m_view->Camera()->Copy(m_animation->CameraEnd());
        m_view->Invalidate();
        setAskNextFrame();
    }
    if (toAskNextFrame()) // a preset turn is playing: draw its next frame
        QMetaObject::invokeMethod(this, qOverload<>(&QWidget::update), Qt::QueuedConnection);
}

bool Viewport::isAnimating() const
{
    return !m_animation.IsNull() && !m_animation->IsStopped();
}

void Viewport::applyProjection()
{
    const Handle(Graphic3d_Camera)& camera = m_view->Camera();
    const auto type = m_perspective && !m_planView ? Graphic3d_Camera::Projection_Perspective : Graphic3d_Camera::Projection_Orthographic;
    if (camera->ProjectionType() != type) {
        // Keep what is seen at the target: an orthographic scale becomes a perspective distance and back.
        const double scale = camera->Scale();
        camera->SetProjectionType(type);
        camera->SetScale(scale);
    }
    if (type == Graphic3d_Camera::Projection_Perspective)
        camera->SetFOVy(g_fieldOfView); // D92: the preference (45° by default)
    m_view->Invalidate();
}

void Viewport::setCamera(const gp_Pnt& eye, const gp_Pnt& center, const gp_Dir& up, bool perspective,
    double fov, double scale)
{
    m_planView = false;
    m_perspective = perspective;
    const Handle(Graphic3d_Camera)& camera = m_view->Camera();
    camera->SetEye(eye);
    camera->SetCenter(center);
    camera->SetUp(up);
    camera->OrthogonalizeUp();
    if (perspective) {
        camera->SetProjectionType(Graphic3d_Camera::Projection_Perspective);
        camera->SetFOVy(fov > 0.0 ? fov : g_fieldOfView);
    } else {
        camera->SetProjectionType(Graphic3d_Camera::Projection_Orthographic);
        if (scale > 0.0)
            camera->SetScale(scale);
    }
    m_view->Invalidate();
    update();
}

void Viewport::setFieldOfView(double degrees)
{
    g_fieldOfView = degrees;
}

double Viewport::fieldOfView()
{
    return g_fieldOfView;
}

void Viewport::setBoxMode(BoxMode mode)
{
    s_boxMode = mode;
}

Viewport::BoxMode Viewport::boxMode()
{
    return s_boxMode;
}

void Viewport::setMarqueeSelection(bool on)
{
    s_marquee = on;
}

bool Viewport::marqueeSelection()
{
    return s_marquee;
}

Viewport::BoxMode Viewport::boxModeFrom(const QString& preference)
{
    if (preference == QLatin1String("partial"))
        return BoxMode::Partial;
    if (preference == QLatin1String("entire"))
        return BoxMode::Entire;
    return BoxMode::Direction;
}

void Viewport::setHomeView(const gp_Dir& dir, const gp_Dir& up)
{
    g_homeDir = dir;
    g_homeUp = up;
}

gp_Dir Viewport::homeDir() { return g_homeDir; }
gp_Dir Viewport::homeUp() { return g_homeUp; }

gp_Dir Viewport::currentViewDirection() const
{
    return m_view->Camera()->Direction().Reversed(); // target -> eye, as preset views
}

gp_Dir Viewport::currentViewUp() const
{
    return m_view->Camera()->Up();
}

void Viewport::useCurrentViewAsHome()
{
    setHomeView(currentViewDirection(), currentViewUp());
}

void Viewport::setPerspective(bool on)
{
    AbortViewAnimation();
    m_perspective = on;
    applyProjection();
    update();
}

void Viewport::setWalkMode(bool on)
{
    if (m_walk == on)
        return;
    if (on) {
        if (m_planView)
            return; // a plan is not a first-person view
        m_walkWasPerspective = m_perspective;
        setPerspective(true);
        m_walk = true;
        m_walkKeys.clear();
        m_walkClock.start();
        if (!m_walkTimer) {
            m_walkTimer = new QTimer(this);
            m_walkTimer->setInterval(16);
            connect(m_walkTimer, &QTimer::timeout, this, &Viewport::walkTick);
        }
        m_walkTimer->start();
        setFocus(Qt::OtherFocusReason);
        grabKeyboard();
        m_context->ClearDetected(false);
        update();
    } else {
        m_walk = false;
        m_walkLooking = false;
        m_walkKeys.clear();
        if (m_walkTimer)
            m_walkTimer->stop();
        releaseKeyboard();
        setPerspective(m_walkWasPerspective);
        update();
    }
}

void Viewport::walkTick()
{
    if (!m_walk || !m_view)
        return;
    const double dt = std::clamp(m_walkClock.restart() / 1000.0, 0.001, 0.1);
    const Handle(Graphic3d_Camera) cam = m_view->Camera();
    gp_Vec forward(cam->Direction());
    gp_Vec up(cam->Up());
    gp_Vec right = forward.Crossed(up);
    if (right.Magnitude() < 1e-9 || forward.Magnitude() < 1e-9)
        return;
    forward.Normalize();
    right.Normalize();
    up.Normalize();
    auto pressed = [this](int key) { return m_walkKeys.contains(key); };
    gp_Vec move;
    if (pressed(Qt::Key_W) || pressed(Qt::Key_Up))
        move += forward;
    if (pressed(Qt::Key_S) || pressed(Qt::Key_Down))
        move -= forward;
    if (pressed(Qt::Key_D) || pressed(Qt::Key_Right))
        move += right;
    if (pressed(Qt::Key_A) || pressed(Qt::Key_Left))
        move -= right;
    if (pressed(Qt::Key_E) || pressed(Qt::Key_PageUp))
        move += up;
    if (pressed(Qt::Key_Q) || pressed(Qt::Key_PageDown))
        move -= up;
    if (move.Magnitude() < 1e-9)
        return;
    move.Normalize();
    const bool run = QGuiApplication::keyboardModifiers() & Qt::ShiftModifier;
    move *= (run ? 9.0 : 3.2) * dt;
    const gp_Pnt eye = cam->Eye().Translated(move);
    const gp_Pnt centre = cam->Center().Translated(move);
    cam->SetEyeAndCenter(eye, centre);
    m_view->Redraw();
    update();
}

void Viewport::walkLook(double dx, double dy)
{
    const Handle(Graphic3d_Camera) cam = m_view->Camera();
    const gp_Pnt eye = cam->Eye();
    gp_Vec forward(cam->Direction());
    gp_Vec up(cam->Up());
    gp_Vec right = forward.Crossed(up);
    if (forward.Magnitude() < 1e-9 || right.Magnitude() < 1e-9)
        return;
    forward.Rotate(gp_Ax1(eye, gp_Dir(0, 0, 1)), -dx * 0.0035);
    forward.Rotate(gp_Ax1(eye, gp_Dir(right)), -dy * 0.0035);
    if (std::abs(forward.Z()) > 0.995)
        return; // do not roll over the pole
    cam->SetEyeAndCenter(eye, eye.Translated(forward.Normalized() * std::max(cam->Distance(), 1.0)));
    m_view->Redraw();
    update();
}

void Viewport::setStandardView(V3d_TypeOfOrientation orientation, bool animate)
{
    // D91: preset views (cube faces and Alt+1…0) always zoom to fit, like Revit's cube (supersedes
    // D76's keep-zoom).
    if (!m_planView)
        goTo(viewDirection(orientation), viewUp(orientation), animate, true);
}

void Viewport::homeView(bool animate)
{
    if (!m_planView)
        goTo(g_homeDir, g_homeUp, animate, true);
}

namespace {

// Whether any part of the box is inside the camera's view (for perspective, a box reaching behind
// the eye counts as seen).
bool boxInView(const Handle(Graphic3d_Camera)& camera, const Bnd_Box& box)
{
    double x0, y0, z0, x1, y1, z1;
    box.Get(x0, y0, z0, x1, y1, z1);
    double minX = 1e300, minY = 1e300, maxX = -1e300, maxY = -1e300;
    const gp_Vec forward(camera->Direction());
    for (int i = 0; i < 8; ++i) {
        const gp_Pnt p(i & 1 ? x1 : x0, i & 2 ? y1 : y0, i & 4 ? z1 : z0);
        if (!camera->IsOrthographic() && gp_Vec(camera->Eye(), p).Dot(forward) <= 0)
            return true;
        const gp_Pnt n = camera->Project(p);
        minX = std::min(minX, n.X());
        maxX = std::max(maxX, n.X());
        minY = std::min(minY, n.Y());
        maxY = std::max(maxY, n.Y());
    }
    return maxX >= -1 && minX <= 1 && maxY >= -1 && minY <= 1;
}

} // namespace

void Viewport::goTo(const gp_Dir& dir, const gp_Dir& up, bool animate, bool fit)
{
    AbortViewAnimation();
    const Handle(Graphic3d_Camera)& camera = m_view->Camera();
    // Same target, distance and zoom, seen from the preset's side.
    Handle(Graphic3d_Camera) end = new Graphic3d_Camera();
    end->Copy(camera);
    const gp_Pnt center = end->Center();
    end->SetEyeAndCenter(center.Translated(gp_Vec(dir) * end->Distance()), center);
    end->SetUp(up);
    end->OrthogonalizeUp();
    const Bnd_Box box = boundsOf({});
    // Fit all needs a window for the view's aspect ratio; headless tests have none (nothing to fit).
    if (!box.IsVoid() && ensureWindow() && (fit || !boxInView(end, box))) {
        // Fit all on the end camera, with Fit all's margin.
        Handle(Graphic3d_Camera) saved = new Graphic3d_Camera();
        saved->Copy(camera);
        camera->Copy(end);
        m_view->FitAll(box, 0.05, false);
        end->Copy(camera);
        camera->Copy(saved);
        m_fitScale = end->Scale();
    }
    animateTo(end, animate);
}

void Viewport::animateTo(const Handle(Graphic3d_Camera)& end, bool animate)
{
    if (!animate || m_animationSeconds <= 0 || m_view->Window().IsNull() || !isVisible()) {
        m_view->Camera()->Copy(end);
        m_view->Invalidate();
        update();
        return;
    }
    Handle(Graphic3d_Camera) start = new Graphic3d_Camera();
    start->Copy(m_view->Camera());
    m_animation->SetView(m_view);
    m_animation->SetCameraStart(start);
    m_animation->SetCameraEnd(end);
    m_animation->SetOwnDuration(m_animationSeconds);
    m_animation->StartTimer(0.0, 1.0, true, false);
    update();
}

void Viewport::orbitBy(double dx, double dy)
{
    AbortViewAnimation();
    const Handle(Graphic3d_Camera)& camera = m_view->Camera();
    const gp_Pnt center = camera->Center();
    const double perPixel = 0.6 * M_PI / 180.0;
    // Like turning the cube by hand: right turns the model to the right, down tips its top towards you.
    gp_Trsf yaw;
    yaw.SetRotation(gp_Ax1(center, gp::DZ()), -dx * perPixel);
    camera->Transform(yaw);
    const gp_Dir side = camera->Direction().Crossed(camera->Up());
    gp_Trsf pitch;
    pitch.SetRotation(gp_Ax1(center, side), -dy * perPixel);
    Handle(Graphic3d_Camera) next = new Graphic3d_Camera();
    next->Copy(camera);
    next->Transform(pitch);
    if (std::abs(next->Direction().Z()) < 0.995) // never past straight down or up
        camera->Copy(next);
    m_view->Invalidate();
    update();
}

} // namespace kimbim
