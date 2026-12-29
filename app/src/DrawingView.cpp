// SPDX-License-Identifier: GPL-3.0-or-later
#include "DrawingView.h"

#include <QContextMenuEvent>
#include <QJsonArray>
#include <QJsonDocument>
#include <QKeyEvent>
#include <QMenu>
#include <QHBoxLayout>
#include <QLabel>
#include <QMouseEvent>
#include <QPainter>
#include <QPushButton>
#include <QRegularExpression>
#include <QSet>
#include <QSvgRenderer>
#include <QVBoxLayout>
#include <QWheelEvent>

#include <algorithm>
#include <cmath>

namespace kimbim {

DrawingView::DrawingView(const QString& guid, QWidget* parent)
    : QWidget(parent)
    , m_guid(guid)
    , m_renderer(new QSvgRenderer(this))
    , m_bar(new QWidget(this))
    , m_barText(new QLabel(m_bar))
    , m_regenerate(new QPushButton(tr("Regenerate"), m_bar))
{
    setObjectName(QStringLiteral("drawingView"));
    setAutoFillBackground(true);
    QPalette pal = palette();
    pal.setColor(QPalette::Window, QColor(0x8a, 0x8f, 0x96)); // the desk around the paper
    setPalette(pal);
    m_bar->setAutoFillBackground(true);
    QPalette barPal = m_bar->palette();
    barPal.setColor(QPalette::Window, QColor(0xff, 0xf3, 0xc4));
    m_bar->setPalette(barPal);
    auto* row = new QHBoxLayout(m_bar);
    row->setContentsMargins(8, 4, 8, 4);
    row->addWidget(m_barText, 1);
    row->addWidget(m_regenerate);
    m_column = new QVBoxLayout(this);
    auto* column = m_column;
    column->setContentsMargins(0, 0, 0, 0);
    column->setSpacing(0);
    column->addWidget(m_bar);
    column->addStretch(1);
    connect(m_regenerate, &QPushButton::clicked, this, [this] { emit regenerateRequested(m_guid); });
    updateBar();
}

bool DrawingView::setSvg(const QByteArray& svg)
{
    if (!m_renderer->load(svg))
        return false;
    const std::optional<QPointF> before = m_fitted && m_drawable && m_toSvg ? std::optional(viewToWidget({0, 0})) : std::nullopt;
    m_svg = svg;
    readPlane();
    if (!m_fitted)
        fit();
    else if (before && m_toSvg) // the paper grew around a new element: what is drawn stays where it is
        m_offset += *before - viewToWidget({0, 0});
    update();
    return true;
}

bool DrawingView::hasDrawing() const
{
    return m_renderer->isValid();
}

QSizeF DrawingView::paperSize() const
{
    return m_renderer->isValid() ? m_renderer->viewBoxF().size() : QSizeF();
}

void DrawingView::setStale(bool stale)
{
    m_stale = stale;
    updateBar();
}

void DrawingView::setBusy(bool busy)
{
    m_busy = busy;
    updateBar();
}

void DrawingView::updateBar()
{
    m_barText->setText(m_busy ? tr("Generating the drawing...")
                              : tr("The model has changed since this drawing was generated."));
    m_regenerate->setEnabled(!m_busy);
    m_bar->setVisible(m_busy || m_stale);
}

void DrawingView::fit()
{
    const QSizeF paper = paperSize();
    if (paper.isEmpty() || width() < 10 || height() < 10)
        return;
    m_scale = std::min(width() * 0.9 / paper.width(), height() * 0.9 / paper.height());
    m_offset = QPointF((width() - paper.width() * m_scale) / 2, (height() - paper.height() * m_scale) / 2);
    m_fitted = true;
    update();
}

QRectF DrawingView::paperRect() const
{
    return QRectF(m_offset, paperSize() * m_scale);
}

void DrawingView::paintEvent(QPaintEvent*)
{
    QPainter p(this);
    if (!m_renderer->isValid()) {
        p.drawText(rect(), Qt::AlignCenter, m_busy ? tr("Generating the drawing...") : tr("No drawing yet"));
        return;
    }
    const QRectF paper = paperRect();
    p.fillRect(paper, Qt::white);
    p.setRenderHint(QPainter::Antialiasing);
    m_renderer->render(&p, paper);
    if (m_dragging && m_panFrom) { // where the dragged drawing goes, or its new size
        const QRectF r = m_resizing ? resizedRect(*m_panFrom) : m_dragging->rect;
        const QPointF delta = m_resizing ? QPointF() : (*m_panFrom - m_dragStart) / m_scale;
        p.setPen(QPen(QColor(0x1a, 0x4d, 0xc0), 1.5, Qt::DashLine));
        p.drawRect(QRectF(m_offset + (r.topLeft() + delta) * m_scale, r.size() * m_scale));
    }
    const QColor accent(0x1a, 0x4d, 0xc0);
    const auto stroke = [&](const QVector<QPointF>& curve, QPointF shift) {
        QPolygonF line;
        for (const QPointF& q : curve)
            line << viewToWidget(q) + shift;
        p.drawPolyline(line);
    };
    if (!m_selectedMark.isEmpty() && m_toSvg) { // D393
        p.setPen(QPen(accent, 2.0));
        const QPointF shift = m_movingMark && m_panFrom ? *m_panFrom - m_dragStart : QPointF();
        for (const Mark& m : std::as_const(m_marks))
            if (m.guid == m_selectedMark)
                for (const QVector<QPointF>& curve : m.curves)
                    stroke(curve, shift);
        const Mark* m = m_reshaping ? &*m_reshaping : selected(); // D401
        if (m && !m_movingMark && !m_drawing && m->points.size() > 1) {
            if (m_reshaping) {
                p.setPen(QPen(accent, 1.5, Qt::DashLine));
                stroke(m->closed ? m->points + QVector<QPointF>{m->points.first()} : m->points, {});
            }
            p.setPen(QPen(accent, 1.0));
            p.setBrush(Qt::white);
            if (hasMiddles(*m) && !m_reshaping)
                for (int i = 0; i < m->points.size() - (m->closed ? 0 : 1); ++i)
                    p.drawEllipse(viewToWidget(edgeMiddle(*m, i)), 3.0, 3.0);
            for (const QPointF& q : m->points)
                p.drawRect(QRectF(viewToWidget(q) - QPointF(4, 4), QSizeF(8, 8)));
            p.setBrush(Qt::NoBrush);
        }
    }
    if (!m_preview.isEmpty() && m_toSvg) {
        p.setPen(QPen(accent, 1.5));
        for (const QVector<QPointF>& curve : std::as_const(m_preview))
            stroke(curve, {});
    }
    // D98: a picture's resize handle at its bottom-right corner
    p.setPen(QPen(QColor(0x1a, 0x4d, 0xc0), 1.0));
    p.setBrush(Qt::white);
    for (const Placed& pl : std::as_const(m_placed))
        if (pl.kind == QLatin1String("image"))
            p.drawRect(QRectF(m_offset + pl.rect.bottomRight() * m_scale - QPointF(4, 4), QSizeF(8, 8)));
}

// ---------------------------------------------------------------- D393: drawing on the view

void DrawingView::readPlane()
{
    m_toSvg.reset();
    if (!m_drawable)
        return;
    static const QRegularExpression group(
        QStringLiteral("class=\"section\"[^>]*?ifc:plane=\"([^\"]+)\"[^>]*?ifc:matrix3=\"([^\"]+)\""));
    const QRegularExpressionMatch found = group.match(QString::fromUtf8(m_svg));
    const QJsonArray plane = QJsonDocument::fromJson(found.captured(1).toUtf8()).array();
    const QJsonArray m3 = QJsonDocument::fromJson(found.captured(2).toUtf8()).array();
    if (plane.size() < 3 || m3.size() < 2)
        return;
    const auto at = [](const QJsonArray& m, int row, int column) { return m.at(row).toArray().at(column).toDouble(); };
    // The plane's origin along its own right and up axes: where view coordinates start.
    double u0 = 0, v0 = 0;
    for (int i = 0; i < 3; ++i) {
        u0 += at(plane, i, 0) * at(plane, i, 3);
        v0 += at(plane, i, 1) * at(plane, i, 3);
    }
    // svg = m3 * (u - u0, -(v - v0), 1), as viewdraft._paper
    const QTransform local(1, 0, 0, -1, -u0, v0);
    const QTransform paper(at(m3, 0, 0), at(m3, 1, 0), at(m3, 0, 1), at(m3, 1, 1), at(m3, 0, 2), at(m3, 1, 2));
    const QTransform t = local * paper;
    if (t.isInvertible())
        m_toSvg = t;
}

void DrawingView::setDrawable(bool on)
{
    if (on == m_drawable)
        return;
    m_drawable = on;
    setFocusPolicy(on ? Qt::StrongFocus : Qt::NoFocus);
    readPlane();
}

QPointF DrawingView::viewToWidget(QPointF view) const
{
    return m_toSvg ? m_offset + (m_toSvg->map(view) - m_renderer->viewBoxF().topLeft()) * m_scale : QPointF();
}

QPointF DrawingView::widgetToView(QPointF widget) const
{
    return m_toSvg ? m_toSvg->inverted().map(toPaper(widget) + m_renderer->viewBoxF().topLeft()) : QPointF();
}

double DrawingView::metresPerPixel() const
{
    return m_toSvg ? 1.0 / (m_scale * std::hypot(m_toSvg->m11(), m_toSvg->m12())) : 0.0;
}

void DrawingView::setDrawingMode(bool on)
{
    m_drawing = on;
    setMouseTracking(on);
    setCursor(on ? Qt::CrossCursor : Qt::ArrowCursor);
    if (!on)
        m_preview.clear();
    update();
}

void DrawingView::setPreview(const QVector<QVector<QPointF>>& curves)
{
    m_preview = curves;
    update();
}

void DrawingView::setMarks(const QVector<Mark>& marks)
{
    m_marks = marks;
    if (std::none_of(marks.cbegin(), marks.cend(), [this](const Mark& m) { return m.guid == m_selectedMark; }))
        m_selectedMark.clear();
    update();
}

void DrawingView::setSelectedMark(const QString& guid)
{
    m_selectedMark = guid;
    update();
}

QString DrawingView::markAt(QPointF widget) const
{
    QString best;
    double nearest = 6.0; // pixels
    for (const Mark& m : m_marks)
        for (const QVector<QPointF>& curve : m.curves)
            for (int i = 0; i + 1 < curve.size(); ++i) {
                const QPointF a = viewToWidget(curve[i]), d = viewToWidget(curve[i + 1]) - a, w = widget - a;
                const double length = QPointF::dotProduct(d, d);
                const double t = length > 0 ? std::clamp(QPointF::dotProduct(w, d) / length, 0.0, 1.0) : 0.0;
                const QPointF off = w - d * t;
                if (const double away = std::hypot(off.x(), off.y()); away <= nearest) {
                    nearest = away;
                    best = m.guid;
                }
            }
    return best;
}

// The straight pieces of the drawing's paths (not of hatches), in SVG coordinates: visit(first, last) with no
// `first` for the start of a path; false stops.
template <typename Visit> void DrawingView::visitLines(Visit visit) const
{
    static const QRegularExpression path(QStringLiteral("<path([^>]*)\\sd=\"([^\"]+)\""));
    static const QRegularExpression number(QStringLiteral("([MLZz])\\s*(?:(-?[\\d.]+)[ ,](-?[\\d.]+))?"));
    const QString text = QString::fromUtf8(m_svg);
    for (auto it = path.globalMatch(text); it.hasNext();) {
        const QRegularExpressionMatch p = it.next();
        if (p.captured(1).contains(QLatin1String("hatch")))
            continue; // a hatch's lines are no corners
        std::optional<QPointF> first, last;
        for (auto n = number.globalMatch(p.captured(2)); n.hasNext();) {
            const QRegularExpressionMatch c = n.next();
            const bool close = c.captured(1).compare(QLatin1String("z"), Qt::CaseInsensitive) == 0;
            if (close && !first)
                continue;
            const QPointF q = close ? *first : QPointF(c.captured(2).toDouble(), c.captured(3).toDouble());
            if (c.captured(1) == QLatin1String("M")) {
                first = q;
                last.reset();
            }
            if (!visit(last, q))
                return;
            last = q;
        }
    }
}

QVector<std::pair<QPointF, bool>> DrawingView::snapPoints() const
{
    QVector<std::pair<QPointF, bool>> out;
    if (!m_toSvg)
        return out;
    const QTransform back = m_toSvg->inverted();
    QSet<std::pair<qint64, qint64>> seen;
    const auto add = [&](QPointF svg, bool middle) {
        const std::pair<qint64, qint64> key{qRound64(svg.x() * 100), qRound64(svg.y() * 100)};
        if (!seen.contains(key)) {
            seen.insert(key);
            out.append({back.map(svg), middle});
        }
    };
    visitLines([&](const std::optional<QPointF>& from, QPointF to) {
        if (from)
            add((*from + to) / 2, true);
        add(to, false);
        return out.size() < 60000;
    });
    return out;
}

std::optional<QLineF> DrawingView::lineAt(QPointF view, double tolerance) const
{
    if (!m_toSvg)
        return {};
    const QPointF p = m_toSvg->map(view);
    double best = tolerance * std::hypot(m_toSvg->m11(), m_toSvg->m12());
    std::optional<QLineF> found;
    visitLines([&](const std::optional<QPointF>& from, QPointF to) {
        if (from) {
            const QPointF d = to - *from, w = p - *from;
            const double length = QPointF::dotProduct(d, d);
            if (length > 1e-6) {
                const QPointF off = w - d * std::clamp(QPointF::dotProduct(w, d) / length, 0.0, 1.0);
                if (const double away = std::hypot(off.x(), off.y()); away <= best) {
                    best = away;
                    found = QLineF(*from, to);
                }
            }
        }
        return true;
    });
    return found ? std::optional<QLineF>(m_toSvg->inverted().map(*found)) : std::nullopt;
}

// ---------------------------------------------------------------- D401: the handles of the selected element

const DrawingView::Mark* DrawingView::selected() const
{
    const auto it = std::find_if(m_marks.cbegin(), m_marks.cend(), [this](const Mark& m) { return m.guid == m_selectedMark; });
    return m_selectedMark.isEmpty() || it == m_marks.cend() ? nullptr : &*it;
}

bool DrawingView::hasMiddles(const Mark& mark)
{
    return mark.kind == QLatin1String("polyline") || mark.kind == QLatin1String("fill");
}

QPointF DrawingView::edgeMiddle(const Mark& mark, int edge)
{
    const QPointF a = mark.points[edge], b = mark.points[(edge + 1) % mark.points.size()];
    const double bulge = mark.bulges.value(edge, 0.0);
    const QPointF d = b - a;
    return (a + b) / 2 + QPointF(-d.y(), d.x()) * bulge / 2; // the arc's middle stands off the chord
}

std::optional<std::pair<int, bool>> DrawingView::handleAt(QPointF widget) const
{
    const Mark* m = m_drawing ? nullptr : selected();
    if (!m || m->points.size() < 2)
        return {};
    std::optional<std::pair<int, bool>> hit;
    double nearest = 7.0; // pixels
    const auto test = [&](QPointF at, int index, bool middle) {
        const QPointF d = viewToWidget(at) - widget;
        if (const double away = std::hypot(d.x(), d.y()); away < nearest) {
            nearest = away;
            hit = {index, middle};
        }
    };
    for (int i = 0; i < m->points.size(); ++i)
        test(m->points[i], i, false);
    if (!hit && hasMiddles(*m))
        for (int i = 0; i < m->points.size() - (m->closed ? 0 : 1); ++i)
            test(edgeMiddle(*m, i), i, true);
    return hit;
}

void DrawingView::adoptStrip(QWidget* strip)
{
    if (strip && strip->parentWidget() != this)
        m_column->insertWidget(0, strip);
}

void DrawingView::mouseDoubleClickEvent(QMouseEvent* event)
{
    const QString mark = m_drawing ? QString() : markAt(event->position());
    if (mark.isEmpty())
        mousePressEvent(event); // a double click with a tool is its second click (it ends a polyline)
    else
        emit markEditRequested(mark);
}

void DrawingView::keyPressEvent(QKeyEvent* event)
{
    if (m_drawing && (event->key() == Qt::Key_Return || event->key() == Qt::Key_Enter))
        emit drawingConfirmed();
    else if (m_drawing && event->key() == Qt::Key_Escape)
        emit drawingEnded();
    else if (event->key() == Qt::Key_Escape && !m_selectedMark.isEmpty())
        emit markSelected(QString());
    else if (m_drawing && event->text().size() == 1 && (event->text()[0].isDigit() || event->text() == QLatin1String(".")))
        emit lengthKeyTyped(event->text());
    else
        QWidget::keyPressEvent(event);
}

void DrawingView::wheelEvent(QWheelEvent* event)
{
    if (!m_renderer->isValid())
        return;
    const double factor = std::pow(1.0015, event->angleDelta().y());
    const QPointF at = event->position();
    const double scale = std::clamp(m_scale * factor, 0.05, 200.0);
    m_offset = at - (at - m_offset) * (scale / m_scale); // the point under the cursor stays put
    m_scale = scale;
    update();
}

void DrawingView::mousePressEvent(QMouseEvent* event)
{
    if (m_drawing && isDrawable() && event->button() != Qt::MiddleButton) { // D393
        if (event->button() == Qt::LeftButton)
            emit viewPointClicked(widgetToView(event->position()), metresPerPixel(), event->modifiers());
        else if (event->button() == Qt::RightButton)
            emit drawingEnded();
        return;
    }
    if (isDrawable() && event->button() == Qt::LeftButton) {
        if (const auto handle = handleAt(event->position())) { // D401: drag a point, or an edge's middle: a new point
            Mark m = *selected();
            const auto [index, middle] = *handle;
            const int edges = int(m.points.size()) - (m.closed ? 0 : 1);
            if (hasMiddles(m))
                m.bulges.resize(edges);
            if (middle && event->modifiers() & Qt::AltModifier) { // curve the edge, or make it straight
                m.bulges[index] = std::abs(m.bulges[index]) > 1e-9 ? 0.0 : 0.5;
                emit markPointsEdited(m.guid, m.points, m.bulges);
                return;
            }
            m_handle = index;
            if (middle) { // an arc splits into two of half its sweep
                const double b = m.bulges[index], half = std::abs(b) > 1e-9 ? (std::sqrt(1.0 + b * b) - 1.0) / b : 0.0;
                m.points.insert(index + 1, edgeMiddle(m, index));
                m.bulges[index] = half;
                m.bulges.insert(index + 1, half);
                m_handle = index + 1;
            }
            m_reshaping = m;
            m_dragStart = event->position();
            m_handleSnaps = snapPoints();
            update();
            return;
        }
        const QString mark = markAt(event->position());
        if (!mark.isEmpty() || !m_selectedMark.isEmpty())
            emit markSelected(mark);
        if (!mark.isEmpty()) {
            m_selectedMark = mark;
            m_movingMark = true;
            m_dragStart = event->position();
            m_panFrom = event->position();
            update();
            return;
        }
    }
    if (event->button() == Qt::LeftButton) {
        const QPointF mm = toPaper(event->position());
        for (int i = int(m_placed.size()) - 1; i >= 0; --i) { // D98: a picture's corner resizes it
            const QPointF corner = m_offset + m_placed[i].rect.bottomRight() * m_scale;
            if (m_placed[i].kind == QLatin1String("image") && QLineF(corner, event->position()).length() <= 8) {
                m_dragging = m_placed[i];
                m_resizing = true;
                m_dragStart = event->position();
                return;
            }
        }
        for (int i = int(m_placed.size()) - 1; i >= 0; --i)
            if (m_placed[i].rect.contains(mm)) { // drag a placed drawing (sheet mode)
                m_dragging = m_placed[i];
                m_resizing = false;
                m_dragStart = event->position();
                return;
            }
    }
    if (event->button() == Qt::MiddleButton || event->button() == Qt::LeftButton)
        m_panFrom = event->position();
}

void DrawingView::contextMenuEvent(QContextMenuEvent* event)
{
    if (isDrawable()) { // D401
        if (m_drawing)
            return; // the right button ended the tool
        const auto handle = handleAt(event->pos());
        if (const QString mark = handle ? m_selectedMark : markAt(event->pos()); !mark.isEmpty()) {
            if (mark != m_selectedMark)
                emit markSelected(mark);
            emit markMenuRequested(mark, event->globalPos(), handle && !handle->second ? handle->first : -1);
        }
        return;
    }
    const QPointF mm = toPaper(event->pos());
    for (int i = int(m_placed.size()) - 1; i >= 0; --i)
        if (m_placed[i].rect.contains(mm)) {
            const QString guid = m_placed[i].guid;
            const QString kind = m_placed[i].kind;
            QMenu menu(this);
            QAction* edit = kind == QLatin1String("text") ? menu.addAction(tr("Edit text..."))
                : kind == QLatin1String("titleblock") ? menu.addAction(tr("Edit title block...")) : nullptr;
            QAction* settings = kind.isEmpty() && !guid.startsWith(QLatin1String("legend:"))
                ? menu.addAction(tr("Drawing settings...")) : nullptr;
            QAction* remove = kind == QLatin1String("titleblock") ? nullptr : menu.addAction(tr("Remove from sheet"));
            QAction* chosen = menu.exec(event->globalPos());
            if (chosen && chosen == edit)
                emit placedEditRequested(guid);
            else if (chosen && chosen == settings)
                emit placedSettingsRequested(guid);
            else if (chosen && chosen == remove)
                emit placedRemoveRequested(guid);
            return;
        }
}

void DrawingView::mouseMoveEvent(QMouseEvent* event)
{
    if (m_drawing && isDrawable() && !m_panFrom) {
        emit viewPointMoved(widgetToView(event->position()), metresPerPixel(), event->modifiers());
        return;
    }
    if (m_reshaping) { // D401
        QPointF at = widgetToView(event->position());
        double nearest = 10.0 * metresPerPixel();
        const QPointF from = at;
        for (const auto& [q, middle] : std::as_const(m_handleSnaps))
            if (const double away = std::hypot(q.x() - from.x(), q.y() - from.y()); away < nearest) {
                nearest = away;
                at = q;
            }
        m_reshaping->points[m_handle] = at;
        update();
        return;
    }
    if (m_dragging || m_movingMark) {
        update(); // the outline follows in paintEvent
        m_panFrom = event->position();
        return;
    }
    if (!m_panFrom)
        return;
    m_offset += event->position() - *m_panFrom;
    m_panFrom = event->position();
    update();
}

void DrawingView::mouseReleaseEvent(QMouseEvent* event)
{
    if (m_reshaping) { // D401
        const Mark m = *m_reshaping;
        m_reshaping.reset();
        const QPointF moved = event->position() - m_dragStart;
        if (std::hypot(moved.x(), moved.y()) > 3.0)
            emit markPointsEdited(m.guid, m.points, m.bulges);
        update();
        return;
    }
    if (m_movingMark) { // D393
        m_movingMark = false;
        m_panFrom.reset();
        const QPointF moved = event->position() - m_dragStart;
        if (std::hypot(moved.x(), moved.y()) > 3.0)
            emit markMoved(m_selectedMark, widgetToView(event->position()) - widgetToView(m_dragStart));
        update();
        return;
    }
    if (m_dragging && m_resizing) {
        const QRectF r = resizedRect(event->position());
        const Placed p = *m_dragging;
        m_dragging.reset();
        m_resizing = false;
        m_panFrom.reset();
        if (std::abs(r.width() - p.rect.width()) > 0.5) {
            m_placed.clear(); // stale until the sheet comes back
            emit placedResized(p.guid, r.width());
        }
        update();
        return;
    }
    if (m_dragging) {
        const QPointF delta = (event->position() - m_dragStart) / m_scale;
        const Placed p = *m_dragging;
        m_dragging.reset();
        m_panFrom.reset();
        if (delta.manhattanLength() > 0.5) {
            m_placed.clear(); // stale until the sheet comes back
            emit placedMoved(p.guid, p.rect.topLeft() + delta);
        }
        update();
        return;
    }
    m_panFrom.reset();
}

QRectF DrawingView::resizedRect(QPointF widget) const
{
    // The width follows the corner; the height keeps the picture's proportions.
    const QRectF r = m_dragging ? m_dragging->rect : QRectF();
    if (r.width() <= 0)
        return r;
    const double w = std::max(5.0, toPaper(widget).x() - r.left());
    return QRectF(r.topLeft(), QSizeF(w, w * r.height() / r.width()));
}

void DrawingView::resizeEvent(QResizeEvent*)
{
    if (!m_fitted)
        fit();
}

} // namespace kimbim
