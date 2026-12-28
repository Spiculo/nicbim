// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QByteArray>
#include <QLineF>
#include <QPointF>
#include <QRectF>
#include <QTransform>
#include <QVector>
#include <QWidget>

#include <optional>
#include <utility>

class QLabel;
class QPushButton;
class QVBoxLayout;
class QSvgRenderer;

namespace kimbim {

// One drawing in a tab (Slice 14): the generated SVG, wheel zoom at the cursor, middle-drag pan,
// fit; an "out of date" bar with Regenerate while the model has changed since it was generated.
class DrawingView : public QWidget {
    Q_OBJECT
public:
    explicit DrawingView(const QString& guid, QWidget* parent = nullptr);

    QString guid() const { return m_guid; }
    // Show this SVG (paper millimetres); the old one stays until a new one arrives.
    bool setSvg(const QByteArray& svg);
    bool hasDrawing() const;
    const QByteArray& svg() const { return m_svg; } // the SVG shown (self-test dumps it)
    QSizeF paperSize() const; // millimetres
    void setStale(bool stale);
    bool isStale() const { return m_stale; }
    void setBusy(bool busy);
    void fit();
    double zoom() const { return m_scale; }
    // Sheet mode (Slice 16): drawings placed on the sheet (paper mm, top-left at 0,0) can be dragged
    // with the left button; dragging elsewhere pans.
    struct Placed {
        QString guid;
        QRectF rect; // millimetres on the sheet
        QString kind; // "text" for a sheet text (D91): it can be edited
    };
    void setPlaced(const QVector<Placed>& placed) { m_placed = placed; }
    const QVector<Placed>& placed() const { return m_placed; } // drawings, and legends ("legend:<id>", D74)
    QPointF toPaper(QPointF widget) const { return (widget - m_offset) / m_scale; }

    // D393: drawing on a section, elevation or 3D document. Points are view coordinates: metres on the
    // drawing's plane (right, up), read from the plane the SVG carries.
    struct Mark { // one 2D element drawn on the view
        QString guid;
        QVector<QVector<QPointF>> curves; // what a click hits
        // D401: what its handles move; a text has none, it moves as a whole
        QString kind = {};
        QVector<QPointF> points = {};
        QVector<double> bulges = {}; // tan(sweep/4) per edge of a polyline or fill
        bool closed = false;
    };
    void setDrawable(bool on);
    bool isDrawable() const { return m_drawable && m_toSvg.has_value(); }
    void setDrawingMode(bool on); // a tool is active: clicks are its points, the middle button pans
    void setPreview(const QVector<QVector<QPointF>>& curves);
    const QVector<QVector<QPointF>>& preview() const { return m_preview; }
    void setMarks(const QVector<Mark>& marks);
    const QVector<Mark>& marks() const { return m_marks; }
    void setSelectedMark(const QString& guid);
    QString selectedMark() const { return m_selectedMark; }
    QString markAt(QPointF widget) const;
    // The ends and middles of the drawn lines, for snapping: {point, true for a middle}.
    QVector<std::pair<QPointF, bool>> snapPoints() const;
    static bool hasMiddles(const Mark& mark); // D401: points can be added on its edges and removed
    double metresPerPixel() const;
    // D401: the drawn straight line nearest a view point, for trimming to it.
    std::optional<QLineF> lineAt(QPointF view, double tolerance) const;
    // The handle at a widget position of the selected element: {point or edge index, true for an edge's middle}.
    std::optional<std::pair<int, bool>> handleAt(QPointF widget) const;
    QPointF viewToWidget(QPointF view) const;
    QPointF widgetToView(QPointF widget) const;
    void adoptStrip(QWidget* strip); // the tool options, above the drawing
    QString drawnKey() const { return m_drawnKey; } // the state of the 2D elements the SVG shows
    void setDrawnKey(const QString& key) { m_drawnKey = key; }

signals:
    void regenerateRequested(const QString& guid);
    void placedMoved(const QString& drawing, QPointF topLeftMm);
    void placedRemoveRequested(const QString& drawing); // right-click > Remove from sheet
    void placedEditRequested(const QString& drawing);   // right-click > Edit text (a sheet text)
    void placedSettingsRequested(const QString& drawing); // right-click > Drawing settings (title, scale, position)
    void placedResized(const QString& drawing, double widthMm); // D98: a picture's corner dragged
    // D393: the pointer in view coordinates while a tool draws; Enter, Esc and typed digits.
    void viewPointMoved(QPointF view, double metresPerPixel, Qt::KeyboardModifiers modifiers);
    void viewPointClicked(QPointF view, double metresPerPixel, Qt::KeyboardModifiers modifiers);
    void drawingConfirmed();
    void drawingEnded();
    void lengthKeyTyped(const QString& text);
    void markSelected(const QString& guid); // empty: nothing
    void markMoved(const QString& guid, QPointF delta);
    void markEditRequested(const QString& guid); // double click
    void markPointsEdited(const QString& guid, const QVector<QPointF>& points, const QVector<double>& bulges); // D401
    void markMenuRequested(const QString& guid, QPoint global, int point); // point: the handle there, or -1

protected:
    void paintEvent(QPaintEvent* event) override;
    void wheelEvent(QWheelEvent* event) override;
    void mousePressEvent(QMouseEvent* event) override;
    void contextMenuEvent(QContextMenuEvent* event) override;
    void mouseMoveEvent(QMouseEvent* event) override;
    void mouseReleaseEvent(QMouseEvent* event) override;
    void resizeEvent(QResizeEvent* event) override;
    void mouseDoubleClickEvent(QMouseEvent* event) override;
    void keyPressEvent(QKeyEvent* event) override;

private:
    QRectF paperRect() const; // where the drawing is painted, widget pixels
    void updateBar();

    QString m_guid;
    QSvgRenderer* m_renderer;
    QByteArray m_svg;
    QWidget* m_bar;
    QLabel* m_barText;
    QPushButton* m_regenerate;
    double m_scale = 1.0; // pixels per paper millimetre
    QPointF m_offset;     // widget position of the paper's top-left corner
    bool m_fitted = false;
    bool m_stale = false;
    bool m_busy = false;
    std::optional<QPointF> m_panFrom;
    QVector<Placed> m_placed;
    // The placed drawing being dragged, a copy: the sheet can be refreshed (setPlaced) mid-drag.
    std::optional<Placed> m_dragging;
    bool m_resizing = false; // D98: dragging a picture's bottom-right corner (its size, proportions kept)
    QRectF resizedRect(QPointF widget) const;
    QPointF m_dragStart;     // widget position where the drag started
    // D393
    void readPlane(); // view coordinates -> SVG coordinates, from the SVG's plane
    QVBoxLayout* m_column = nullptr;
    bool m_drawable = false;
    bool m_drawing = false;
    std::optional<QTransform> m_toSvg; // view coordinates -> SVG coordinates (the viewBox is added later)
    QVector<QVector<QPointF>> m_preview;
    QVector<Mark> m_marks;
    QString m_selectedMark;
    bool m_movingMark = false;
    // D401: the point being dragged, in a copy of the element's points
    const Mark* selected() const;
    static QPointF edgeMiddle(const Mark& mark, int edge);
    template <typename Visit> void visitLines(Visit visit) const; // the SVG's paths, in SVG coordinates
    std::optional<Mark> m_reshaping;
    int m_handle = -1;
    QVector<std::pair<QPointF, bool>> m_handleSnaps;
    QString m_drawnKey;
};

} // namespace kimbim
