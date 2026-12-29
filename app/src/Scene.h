// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <AIS_InteractiveContext.hxx>

class QOpenGLContext;
class QOffscreenSurface;
#include <OpenGl_Context.hxx>
#include <V3d_DirectionalLight.hxx>
#include <V3d_AmbientLight.hxx>
#include <V3d_View.hxx>
#include <V3d_Viewer.hxx>

#include <QColor>
#include <QHash>
#include <QObject>
#include <QPointer>
#include <QSet>
#include <QString>

#include <vector>

#include "ElementBatch.h"
#include "Graphics.h"

namespace kimbim {

// The loaded model as OCCT shows it (D71): one viewer and interactive context, the element batches,
// the selection, element colours and layer state. Each tab's Viewport is one V3d_View of it, so a 3D
// tab and plan tabs show one loaded model and select together.
class Scene : public QObject {
    Q_OBJECT
public:
    explicit Scene(QObject* parent = nullptr);

    const Handle(V3d_Viewer)& viewer() const { return m_viewer; }
    const Handle(AIS_InteractiveContext)& context() const { return m_context; }
    Handle(V3d_View) createView();                 // emits viewsChanged()
    /// The first view created. macOS renders every other view through its window (see Viewport).
    const Handle(V3d_View)& mainView() const { return m_mainView; }
#ifdef __APPLE__
    // macOS renders each view offscreen: one GL context (and its OCCT wrapper) for the whole scene, so
    // every view sees the same GPU resources. A context per view showed the first view and blank others.
    QPointer<QOpenGLContext> offGl;      // the offscreen GL context every view renders with
    QPointer<QOffscreenSurface> offSurface;
    Handle(OpenGl_Context) offContext;   // the driver's one OCCT state over it
#endif
    void removeView(const Handle(V3d_View)& view); // emits viewsChanged()
    void changed();                                // emits redrawRequested(): every view repaints
    void elementsChanged();                        // elementsAltered() (views rebuild their poché), then changed()

    // Shared model state, used by the views (was in Viewport).
    struct Loc {
        int batch;
        int index;
    };
    std::vector<Handle(ElementBatch)> batches;
    QHash<QString, Loc> locate;
    QHash<QString, QColor> colors;
    QSet<QString> layerHidden, layerLocked;
    bool linesOnly = false;
    bool whiteModel = false; // D96: Archicad's white model 3D style (surfaces white, glass kept)
    bool sketch = false;     // D206: paper-and-pencil style
    bool xray = false;       // D206: see-through surfaces so every edge reads
    // D96/D206: the display mode the 3D style gives every batch (lines only > sketch > white > shaded).
    int displayMode() const
    {
        return linesOnly ? ElementBatch::LinesOnly
             : sketch    ? ElementBatch::Sketch
             : whiteModel ? ElementBatch::White
                          : ElementBatch::Shaded;
    }
    void setShadows(bool on); // D96: the sun casts shadows (shadow map) in shaded and white views
    /// D422: photo light for pictures (render, pathtrace): a warm sun, a cool sky ambient and a soft sky fill
    /// instead of the flat working light; off restores the working light.
    void setPhotoLighting(bool on);
    // D96: where the sun is (a unit vector towards it, world plan axes); below the horizon it only lights.
    void setSunDirection(double x, double y, double z);
    gp_Dir sunDirection() const;
    bool shadows() const { return m_shadows; }
    Graphics graphics;        // D73: the current purpose, resolved
    bool trueWeights = false; // D73: View > True line weights
    bool quietSelection = false;
    int nextIdBase = 0;
    std::vector<int> idBases; // per batch, for decoding ids

signals:
    void redrawRequested();
    void elementsAltered();
    void viewsChanged();

private:
    Handle(V3d_Viewer) m_viewer;
    Handle(AIS_InteractiveContext) m_context;
    Handle(V3d_DirectionalLight) m_sun;
    Handle(V3d_View) m_mainView; // the first view created; macOS renders the others through it
    Handle(V3d_AmbientLight) m_ambient;
    Handle(V3d_DirectionalLight) m_fill;
    bool m_shadows = false;
};

} // namespace kimbim
