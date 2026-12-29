// SPDX-License-Identifier: GPL-3.0-or-later
// D84: the 2D drafting tools of the main window (doc 14 §12): Line, Polyline, Arc/circle, Rectangle
// and Fill in the Plane group. The clicking is DraftTool's; the shapes are python/kimbim/drafting.py's
// (IfcAnnotation on the level), one undo step each.
#include <QLineEdit>
#include <QComboBox>
#include <QJsonArray>
#include <QJsonDocument>
#include <QSpinBox>
#include <QToolButton>

#include <cmath>

#include "DraftTool.h"
#include "LevelsBar.h"
#include "MainWindow.h"
#include "SectionPath.h"
#include "StatusStrip.h"
#include "ToolOptionsBar.h"
#include "Viewport.h"

namespace kimbim {

namespace {

QString compact(const QJsonValue& v)
{
    return QString::fromUtf8(v.isArray() ? QJsonDocument(v.toArray()).toJson(QJsonDocument::Compact)
                                         : QJsonDocument(v.toObject()).toJson(QJsonDocument::Compact));
}

QPointF point(const QJsonValue& v)
{
    const QJsonArray a = v.toArray();
    return QPointF(a.at(0).toDouble(), a.at(1).toDouble());
}

} // namespace

// The annotations listing's drafting fields (annotations.annotations, drafting.shape_data).
void readDrafting(const QJsonObject& o, Viewport::Annotation* a)
{
    for (const auto& c : o.value("curves").toArray()) {
        QVector<QPointF> curve;
        for (const auto& p : c.toArray())
            curve << point(p);
        a->curves << curve;
    }
    for (const auto& d : o.value("dash").toArray())
        a->dash << d.toDouble();
    for (const auto& p : o.value("area").toArray())
        a->area << point(p);
    for (const auto& h : o.value("hatch").toArray()) {
        const QJsonArray s = h.toArray();
        a->hatch << QLineF(s.at(0).toDouble(), s.at(1).toDouble(), s.at(2).toDouble(), s.at(3).toDouble());
    }
    a->solid = o.value("solid").toBool();
    a->backgroundPen = o.value("background_pen").toInt(0);
    a->outlinePen = o.value("outline_pen").toInt(-1);
    if (o.contains("label_at")) {
        a->labelAt = point(o.value("label_at"));
        a->text = o.value("area_text").toString();
    }
    // D87 symbols: filled polygons and text labels besides the curves.
    a->symbol = o.value("symbol").toBool();
    for (const auto& sv : o.value("solids").toArray()) {
        QVector<QPointF> solid;
        for (const auto& p : sv.toArray())
            solid << point(p);
        a->solids << solid;
    }
    for (const auto& lv : o.value("labels").toArray()) {
        const QJsonObject l = lv.toObject();
        const QString anchor = l.value("anchor").toString();
        a->labels << Viewport::Annotation::Label{l.value("text").toString(), point(l.value("at")), l.value("size").toDouble(2.5),
            anchor == QLatin1String("start") ? -1 : anchor == QLatin1String("end") ? 1 : 0};
    }
}

bool MainWindow::isDraftTool(Tool tool)
{
    return tool == Tool::Line || tool == Tool::Polyline || tool == Tool::ArcCircle || tool == Tool::Rectangle
        || tool == Tool::Fill || tool == Tool::Cloud // D87: a revision cloud is drawn like a fill
        || tool == Tool::Area || tool == Tool::RoomSeparator; // D392
}

void MainWindow::setupDraftTools(ToolOptionsBar* bar)
{
    m_draftTool = new DraftTool(this);
    m_draftArcMode = new QComboBox(bar);
    m_draftArcMode->setObjectName(QStringLiteral("draftArcMode"));
    m_draftArcMode->setToolTip(tr("How the arc or circle is drawn"));
    m_draftArcMode->addItem(tr("Circle: centre and radius"), int(DraftTool::Mode::Circle));
    m_draftArcMode->addItem(tr("Arc: three points"), int(DraftTool::Mode::Arc3));
    m_draftArcMode->addItem(tr("Arc: centre, start and end"), int(DraftTool::Mode::ArcCentre));
    m_draftPolyMode = new QComboBox(bar); // D98: Archicad's Polyline and Spline
    m_draftPolyMode->setObjectName(QStringLiteral("draftPolyMode"));
    m_draftPolyMode->setToolTip(tr("Straight segments, or a smooth curve through the points"));
    m_draftPolyMode->addItem(tr("Polyline"), int(DraftTool::Mode::Polyline));
    m_draftPolyMode->addItem(tr("Spline"), int(DraftTool::Mode::Spline));
    m_draftLineType = new QComboBox(bar);
    m_draftLineType->setObjectName(QStringLiteral("draftLineType"));
    m_draftLineType->setToolTip(tr("Line type"));
    m_draftPattern = new QComboBox(bar);
    m_draftPattern->setObjectName(QStringLiteral("draftPattern"));
    m_draftPattern->setToolTip(tr("Fill pattern (Graphics > fill patterns are project settings)"));
    m_draftBackground = new QSpinBox(bar);
    m_draftBackground->setObjectName(QStringLiteral("draftBackground"));
    m_draftBackground->setRange(0, 255);
    m_draftBackground->setSpecialValueText(tr("No background"));
    m_draftBackground->setPrefix(tr("Background pen "));
    m_draftBackground->setToolTip(tr("The fill's background pen (0: none, the model shows through)"));
    m_draftShowArea = new QToolButton(bar);
    m_draftShowArea->setObjectName(QStringLiteral("draftShowArea"));
    m_draftShowArea->setText(tr("Area"));
    m_draftShowArea->setCheckable(true);
    m_draftShowArea->setToolTip(tr("Show the fill's area in its middle"));
    m_draftOutline = new QSpinBox(bar); // D92: the fill's outline pen
    m_draftOutline->setObjectName(QStringLiteral("draftOutlinePen"));
    m_draftOutline->setRange(-1, 255);
    m_draftOutline->setSpecialValueText(tr("Same as the fill"));
    m_draftOutline->setValue(-1);
    m_draftOutline->setPrefix(tr("Outline pen "));
    m_draftOutline->setToolTip(tr("The fill's outline pen (-1: the fill's own pen; 0: no outline)"));
    m_draftPatternScale = new QComboBox(bar); // D92
    m_draftPatternScale->setObjectName(QStringLiteral("draftPatternScale"));
    m_draftPatternScale->addItem(tr("Paper pattern"), QStringLiteral("paper"));
    m_draftPatternScale->addItem(tr("Model pattern"), QStringLiteral("model"));
    m_draftPatternScale->setToolTip(tr("Paper: the pattern keeps its printed spacing at every drawing scale; "
                                       "model: its spacing grows with the model"));
    for (QWidget* w : std::initializer_list<QWidget*>{m_draftArcMode, m_draftPolyMode, m_draftLineType, m_draftPattern, m_draftBackground,
                                                      m_draftShowArea, m_draftOutline, m_draftPatternScale}) {
        w->setVisible(false);
        bar->addField(w);
    }
    m_areaScheme = new QComboBox(bar); // D392
    m_areaScheme->setObjectName(QStringLiteral("areaScheme"));
    m_areaScheme->addItem(tr("Rentable"), QStringLiteral("rentable"));
    m_areaScheme->addItem(tr("Gross"), QStringLiteral("gross"));
    m_areaName = new QLineEdit(bar);
    m_areaName->setObjectName(QStringLiteral("areaName"));
    m_areaName->setPlaceholderText(tr("Name"));
    m_areaName->setMaximumWidth(140);
    for (QWidget* w : std::initializer_list<QWidget*>{m_areaScheme, m_areaName}) {
        w->setVisible(false);
        bar->addField(w);
    }
    connect(m_draftArcMode, &QComboBox::currentIndexChanged, this, [this] {
        if (m_tool == Tool::ArcCircle && m_draftArcMode->currentIndex() >= 0) {
            m_draftTool->setMode(DraftTool::Mode(m_draftArcMode->currentData().toInt()));
            m_status->showMessage(m_draftTool->hint());
        }
    });
    connect(m_draftPolyMode, &QComboBox::currentIndexChanged, this, [this] {
        if (m_tool == Tool::Polyline) {
            m_draftTool->setMode(DraftTool::Mode(m_draftPolyMode->currentData().toInt()));
            m_status->showMessage(m_draftTool->hint());
        }
    });
    connect(m_draftTool, &DraftTool::previewChanged, this, &MainWindow::updateToolPreview);
    connect(m_draftTool, &DraftTool::rejected, this, [this](const QString& why) { m_status->showMessage(why); });
    connect(m_draftTool, &DraftTool::shapeFinished, this,
        [this](const QString& kind, const QVector<QPointF>& points, bool closed) {
            if (m_tool == Tool::Cloud)
                addCloud(points); // D87 (MarkupTools.cpp)
            else if (m_tool == Tool::Area)
                addArea(points);
            else if (m_tool == Tool::RoomSeparator)
                addRoomSeparator(points);
            else
                addDrafting(kind, points, closed);
        });
}

void MainWindow::startDraftTool(Tool tool)
{
    const bool draft = isDraftTool(tool);
    m_draftArcMode->setVisible(tool == Tool::ArcCircle);
    m_draftPolyMode->setVisible(tool == Tool::Polyline);
    m_draftLineType->setVisible(draft && tool != Tool::Fill && tool != Tool::Cloud && tool != Tool::Area
        && tool != Tool::RoomSeparator);
    m_areaScheme->setVisible(tool == Tool::Area);
    m_areaName->setVisible(tool == Tool::Area);
    for (QWidget* w : std::initializer_list<QWidget*>{m_draftPattern, m_draftBackground, m_draftShowArea,
                                                      m_draftOutline, m_draftPatternScale})
        w->setVisible(tool == Tool::Fill);
    if (!draft) {
        m_draftTool->cancel();
        return;
    }
    // The project's line types and fill patterns (settings tables, D73 / D84), keeping the choice.
    const QJsonObject tables = bridge("graphics_tables").value("tables").toObject();
    auto fillCombo = [](QComboBox* combo, const QStringList& names, const QString& fallback) {
        const QString current = combo->currentText().isEmpty() ? fallback : combo->currentText();
        const QSignalBlocker block(combo);
        combo->clear();
        combo->addItems(names);
        combo->setCurrentIndex(std::max<int>(0, int(names.indexOf(current))));
    };
    fillCombo(m_draftLineType, tables.value("line_types").toObject().keys(), QStringLiteral("Solid"));
    QStringList patterns;
    for (const auto& v : bridge("fill_patterns").value("names").toArray())
        patterns << v.toString();
    fillCombo(m_draftPattern, patterns, QStringLiteral("Diagonal"));
    DraftTool::Mode mode = DraftTool::Mode::Line;
    if (tool == Tool::Polyline)
        mode = DraftTool::Mode(m_draftPolyMode->currentData().toInt());
    else if (tool == Tool::RoomSeparator)
        mode = DraftTool::Mode::Polyline;
    else if (tool == Tool::Rectangle)
        mode = DraftTool::Mode::Rectangle;
    else if (tool == Tool::Fill || tool == Tool::Cloud || tool == Tool::Area)
        mode = DraftTool::Mode::Fill;
    else if (tool == Tool::ArcCircle)
        mode = DraftTool::Mode(m_draftArcMode->currentData().toInt());
    m_draftTool->setMode(mode);
}

void MainWindow::draftPointer(QPointF p, double tolerance, Qt::KeyboardModifiers mods, bool click)
{
    m_draftTool->setTolerance(tolerance);
    m_draftTool->setOrtho(mods & Qt::ShiftModifier);
    if (!click) {
        const Snap s = m_draftTool->move(p);
        QString text = m_draftTool->hint();
        static const char* const names[] = {"", QT_TR_NOOP("endpoint"), QT_TR_NOOP("midpoint"), QT_TR_NOOP("perpendicular"),
            QT_TR_NOOP("on wall"), QT_TR_NOOP("angle"), QT_TR_NOOP("grid"), QT_TR_NOOP("grid crossing"),
            QT_TR_NOOP("on grid line"), QT_TR_NOOP("wall face end"), QT_TR_NOOP("on wall face"), QT_TR_NOOP("centre")};
        if (m_draftTool->isDrawing() && m_draftTool->hover()) {
            const QPointF d = *m_draftTool->hover() - m_draftTool->points().last();
            text = tr("Length %1").arg(formatLength(std::hypot(d.x(), d.y())));
        }
        if (s.kind != Snap::None && s.kind < int(std::size(names)))
            text += QStringLiteral("  ·  ") + tr(names[s.kind]);
        m_status->showMessage(text);
        return;
    }
    if (m_tool == Tool::Fill && (mods & Qt::AltModifier) && !m_draftTool->isDrawing()) {
        fillAt(p); // Archicad's magic wand: the closed shape around the click
        return;
    }
    if (m_tool == Tool::Area && (mods & Qt::AltModifier) && !m_draftTool->isDrawing()) {
        addArea({p}); // the space the walls enclose around the click
        return;
    }
    m_draftTool->click(p);
    m_status->showMessage(m_draftTool->hint());
}

QJsonObject MainWindow::draftOptions(const QString& kind) const
{
    QJsonObject o;
    if (kind == QLatin1String("fill")) {
        o.insert("pattern", m_draftPattern->currentText().isEmpty() ? QStringLiteral("Solid") : m_draftPattern->currentText());
        o.insert("background_pen", m_draftBackground->value());
        o.insert("show_area", m_draftShowArea->isChecked());
        if (m_draftOutline && m_draftOutline->value() >= 0)
            o.insert("outline_pen", m_draftOutline->value());
        if (m_draftPatternScale)
            o.insert("pattern_scale", m_draftPatternScale->currentData().toString());
    } else if (!m_draftLineType->currentText().isEmpty()) {
        o.insert("line_type", m_draftLineType->currentText());
    }
    return o;
}

bool MainWindow::addDrafting(const QString& kind, const QVector<QPointF>& points, bool closed)
{
    QJsonArray pts;
    for (const QPointF& p : points)
        pts.append(QJsonArray{p.x(), p.y()});
    QJsonObject o = draftOptions(kind);
    if (kind == QLatin1String("polyline") || kind == QLatin1String("spline")) // D98: splines close too
        o.insert("closed", closed);
    const QJsonObject r = bridge("add_drafting", {m_levels->activeStorey(), kind, compact(pts), compact(o)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not draw it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    refreshSnapData(); // its ends and middles snap from now on
    m_status->showMessage(m_draftTool->hint());
    return true;
}

bool MainWindow::addArea(const QVector<QPointF>& points)
{
    QJsonArray pts;
    for (const QPointF& p : points)
        pts.append(QJsonArray{p.x(), p.y()});
    const QJsonObject r = bridge("create_area", {m_levels->activeStorey(), compact(pts), m_areaScheme->currentData().toString(),
        m_areaName->text().trimmed()});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not draw it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r); // refreshes the snap points too
    m_areaName->clear(); // the next area has its own name
    m_status->showMessage(tr("Area: %1").arg(formatArea(r.value("area").toDouble())));
    return true;
}

bool MainWindow::addRoomSeparator(const QVector<QPointF>& points)
{
    QJsonArray pts;
    for (const QPointF& p : points)
        pts.append(QJsonArray{p.x(), p.y()});
    const QJsonObject r = bridge("create_room_separator", {m_levels->activeStorey(), compact(pts)});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not draw it: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r); // refreshes the snap points too
    m_status->showMessage(m_draftTool->hint());
    return true;
}

bool MainWindow::fillAt(QPointF p)
{
    const QJsonObject r = bridge("fill_at", {m_levels->activeStorey(), QString::number(p.x(), 'g', 17),
                                                QString::number(p.y(), 'g', 17), compact(draftOptions(QStringLiteral("fill")))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not fill: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    refreshSnapData();
    return true;
}

bool MainWindow::fillFromShape()
{
    if (m_selection.isEmpty()) {
        m_status->showMessage(tr("Select a closed shape to fill first"));
        return false;
    }
    const QJsonObject r = bridge("fill_from_shape", {m_selection.first(),
        compact(draftOptions(QStringLiteral("fill")))});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not fill: %1").arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    refreshSnapData();
    setSelection({r.value("guid").toString()});
    m_status->showMessage(tr("Filled the selected shape"));
    return true;
}

bool MainWindow::draftGripClick(QPointF p, double tolerance, bool ortho, bool remove, bool curve)
{
    auto send = [this](const QVector<QPointF>& pts) {
        QJsonArray arr;
        for (const QPointF& q : pts)
            arr.append(QJsonArray{q.x(), q.y()});
        const int edges = m_gripClosed ? int(pts.size()) : int(pts.size()) - 1;
        QJsonArray arcs;
        for (int i = 0; i < edges; ++i)
            arcs.append(i < m_gripBulges.size() ? m_gripBulges[i] : 0.0);
        QJsonObject r;
        if (m_gripDrawing)
            r = bridge("set_drawing_path", {m_gripGuid, compact(arr), compact(arcs)});
        else if (m_gripSlab)
            r = bridge("set_slab_outline", {m_gripGuid, compact(arr), compact(arcs)});
        else
            r = bridge("set_annotation_points", {m_gripGuid, compact(arr), compact(arcs)});
        if (!r.value("ok").toBool()) {
            m_status->showMessage(tr("Could not move the point: %1").arg(r.value("error").toString()));
            return false;
        }
        afterEdit(r);
        if (!m_gripDrawing)
            refreshSnapData();
        return true;
    };
    if (m_gripIndex >= 0) { // put the point down, snapped
        QVector<QPointF> pts = m_gripPoints;
        const QPointF from = pts[(m_gripIndex + 1) % pts.size()];
        pts[m_gripIndex] = m_draftTool->snapper().snap(p, tolerance, &from, ortho).point;
        // D92: optionally keep a rectangle rectangular while one corner is dragged.
        if (m_gripRect && m_prefs.keepRectanglesRectangular() && pts.size() == 4) {
            const int i = m_gripIndex;
            const QPointF corner = pts[i];
            if (i % 2 == 0) {
                pts[(i + 1) % 4].setY(corner.y());
                pts[(i + 3) % 4].setX(corner.x());
            } else {
                pts[(i + 3) % 4].setY(corner.y());
                pts[(i + 1) % 4].setX(corner.x());
            }
        }
        m_gripIndex = -1;
        m_gripRect = false;
        m_viewport->setPreviewBoxes({});
        send(pts);
        return true;
    }
    // The outlines on the level: drafting shapes and (D98) slabs; D110: section/elevation markers.
    struct Outline {
        QString guid;
        QVector<QPointF> pts;
        QVector<double> bulges;
        QVector<QPointF> mids; // D110: where an add-a-point click lands (an arc's middle)
        bool closed = false, rect = false, slab = false, drawing = false;
    };
    QVector<Outline> outlines;
    for (const auto& v : bridge("annotations", {m_levels->activeStorey()}).value("annotations").toArray()) {
        const QJsonObject o = v.toObject();
        Viewport::Annotation a;
        a.kind = o.value("kind").toString();
        if (!a.isDrafting() || m_viewport->isLocked(o.value("guid").toString()))
            continue;
        Outline out{o.value("guid").toString(), {}, {}, {}, o.value("closed").toBool(), o.value("rect").toBool(), false, false};
        for (const auto& q : o.value("points").toArray())
            out.pts << point(q);
        for (const auto& b : o.value("bulges").toArray())
            out.bulges << b.toDouble();
        outlines << out;
    }
    for (const auto& v : bridge("slab_outlines", {m_levels->activeStorey()}).value("slabs").toArray()) {
        const QJsonObject o = v.toObject();
        if (m_viewport->isLocked(o.value("guid").toString()))
            continue;
        Outline out{o.value("guid").toString(), {}, {}, {}, true, false, true, false};
        for (const auto& q : o.value("points").toArray())
            out.pts << point(q);
        for (const auto& b : o.value("bulges").toArray())
            out.bulges << b.toDouble();
        outlines << out;
    }
    for (const auto& v : bridge("drawings").value("drawings").toArray()) {
        const QJsonObject o = v.toObject();
        if (o.value("kind").toString() == QLatin1String("plan") || m_viewport->isLocked(o.value("guid").toString()))
            continue;
        Outline out{o.value("guid").toString(), {}, {}, {}, false, false, false, true};
        for (const auto& q : o.value("points").toArray())
            out.pts << point(q);
        for (const auto& b : o.value("bulges").toArray())
            out.bulges << b.toDouble();
        if (out.pts.size() >= 2)
            outlines << out;
    }
    for (Outline& o : outlines) { // D110/D218: the middle of each edge (an arc's middle)
        if (!o.mids.isEmpty() || o.pts.size() < 2)
            continue;
        const int edges = o.closed ? int(o.pts.size()) : int(o.pts.size()) - 1;
        for (int i = 0; i < edges; ++i) {
            const QPointF a = o.pts[i], b = o.pts[(i + 1) % o.pts.size()];
            const double bulge = i < o.bulges.size() ? o.bulges[i] : 0.0;
            if (std::abs(bulge) < 1e-9) {
                o.mids << (a + b) / 2;
            } else {
                const QVector<QPointF> arc = sampleArc(a, b, bulge, 1.0);
                o.mids << arc[arc.size() / 2];
            }
        }
    }
    // the nearest point, or (adding a point) the nearest edge's middle
    double best = tolerance;
    const Outline* hit = nullptr;
    int index = -1;
    bool middle = false;
    for (const Outline& o : outlines) {
        for (int i = 0; i < o.pts.size(); ++i) {
            const double d = std::hypot(o.pts[i].x() - p.x(), o.pts[i].y() - p.y());
            if (d <= best) {
                best = d;
                hit = &o;
                index = i;
                middle = false;
            }
        }
        const int edges = o.closed ? o.pts.size() : o.pts.size() - 1;
        for (int i = 0; !remove && !o.rect && i < edges; ++i) {
            const QPointF m = i < o.mids.size() ? o.mids[i] : (o.pts[i] + o.pts[(i + 1) % o.pts.size()]) / 2;
            const double d = std::hypot(m.x() - p.x(), m.y() - p.y());
            if (d <= best) {
                best = d;
                hit = &o;
                index = i;
                middle = true;
            }
        }
    }
    if (!hit)
        return false;
    m_gripGuid = hit->guid;
    m_gripSlab = hit->slab;
    m_gripRect = hit->rect;
    m_gripDrawing = hit->drawing;
    m_gripBulges = hit->bulges;
    m_gripClosed = hit->closed;
    if (remove) { // D98: delete the point
        if (hit->pts.size() <= (hit->closed ? 3 : 2)) {
            m_status->showMessage(tr("It needs the points it has"));
            return true;
        }
        QVector<QPointF> pts = hit->pts;
        pts.remove(index);
        if (!hit->rect) {
            // Keep every arc that survives; the two segments joined by a removed middle vertex
            // become one straight segment (their sweeps alone do not define the joined arc).
            QVector<double> nb;
            for (int k = 0; k + 1 < pts.size(); ++k) {
                const int a = k < index ? k : k + 1;
                const int b = (k + 1) < index ? (k + 1) : (k + 2);
                nb << (b == a + 1 ? hit->bulges.value(a, 0.0) : 0.0);
            }
            m_gripBulges = nb;
        }
        send(pts);
        return true;
    }
    m_gripPoints = hit->pts;
    m_gripClosed = hit->closed;
    if (curve && middle) { // D218: Alt+click an edge's middle to curve it, again to straighten it
        QVector<double> nb = hit->bulges;
        const int edges = hit->closed ? int(hit->pts.size()) : int(hit->pts.size()) - 1;
        while (nb.size() < edges)
            nb << 0.0;
        const bool wasCurved = std::abs(nb.value(index, 0.0)) > 1e-9;
        nb[index] = wasCurved ? 0.0 : 0.5;
        m_gripBulges = nb;
        m_gripIndex = -1;
        send(hit->pts);
        m_status->showMessage(wasCurved ? tr("Edge straightened")
                                        : tr("Edge curved (Alt+click it again to straighten it)"));
        return true;
    }
    m_gripIndex = index;
    if (middle) { // D98: a new point in the edge's middle, picked up
        if (!hit->rect) {
            // D110: split a curved segment into two arcs of half the sweep; its midpoint, for a
            // straight segment, is the chord's middle.
            const double b = index < hit->bulges.size() ? hit->bulges[index] : 0.0;
            QVector<double> nb = hit->bulges;
            QPointF insert = (hit->pts[index] + hit->pts[index + 1]) / 2;
            if (std::abs(b) > 1e-9) {
                const QVector<QPointF> arc = sampleArc(hit->pts[index], hit->pts[index + 1], b, 1.0);
                insert = arc[arc.size() / 2];
                const double half = (std::sqrt(1.0 + b * b) - 1.0) / b;
                nb[index] = half;
                nb.insert(index + 1, half);
            } else {
                nb.insert(index + 1, 0.0);
            }
            m_gripBulges = nb;
            m_gripPoints.insert(index + 1, insert);
        } else {
            m_gripPoints.insert(index + 1, (hit->pts[index] + hit->pts[(index + 1) % hit->pts.size()]) / 2);
        }
        m_gripIndex = index + 1;
    }
    m_status->showMessage(m_gripDrawing ? tr("Click the point's new position (click an edge's middle to add one; Alt+click to curve it)")
                                        : tr("Click the point's new position (Alt+click an edge's middle to curve it; Esc: leave it)"));
    return true;
}

void MainWindow::updateDraftPreview()
{
    if (m_viewport->isSketchView()) {
        m_viewport->setPreviewBoxes({}); // a face sketch has no horizontal preview boxes yet
        return;
    }
    // The shape so far as thin strips on the level (the previews are boxes).
    const double z = m_levels ? m_levels->activeElevation() : 0.0;
    QVector<Viewport::PreviewBox> boxes;
    for (const auto& curve : m_draftTool->preview())
        for (int i = 0; i + 1 < curve.size(); ++i)
            boxes.push_back({curve[i], curve[i + 1], 0.02, z, z + 0.02});
    m_viewport->setPreviewBoxes(boxes);
}

} // namespace kimbim
