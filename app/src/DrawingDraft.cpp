// SPDX-License-Identifier: GPL-3.0-or-later
// D393: the 2D tools on a section, elevation or 3D document. The palette's Line, Polyline, Arc/circle,
// Rectangle, Fill, Text, Dimension and Leader tools draw on the drawing in the front tab (kimbim.viewdraft),
// with the options, snaps and typed lengths they have on a plan. D401: Trim and Tag work there too, and the
// selected element has handles and a menu.
#include <QComboBox>
#include <QDialogButtonBox>
#include <QDialog>
#include <QDoubleSpinBox>
#include <QFormLayout>
#include <QInputDialog>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLineEdit>
#include <QMenu>
#include <QToolButton>

#include <cmath>

#include "DockLayout.h"
#include "DraftTool.h"
#include "DrawingView.h"
#include "MainWindow.h"
#include "StatusStrip.h"
#include "ToolOptionsBar.h"
#include "Units.h"
#include "Viewport.h"

namespace kimbim {

namespace {

constexpr double kSnapPixels = 10.0;

QString compact(const QJsonObject& o)
{
    return QString::fromUtf8(QJsonDocument(o).toJson(QJsonDocument::Compact));
}

QString compact(const QVector<QPointF>& points)
{
    QJsonArray pts;
    for (const QPointF& p : points)
        pts.append(QJsonArray{p.x(), p.y()});
    return QString::fromUtf8(QJsonDocument(pts).toJson(QJsonDocument::Compact));
}

QString num(double v)
{
    return QString::number(v, 'g', 17);
}

} // namespace

bool MainWindow::isViewTool(Tool tool)
{
    return tool == Tool::Line || tool == Tool::Polyline || tool == Tool::ArcCircle || tool == Tool::Rectangle
        || tool == Tool::Fill || tool == Tool::Text || tool == Tool::Dimension || tool == Tool::Leader
        || tool == Tool::Trim || tool == Tool::Tag;
}

DrawingView* MainWindow::draftingView() const
{
    auto* view = qobject_cast<DrawingView*>(m_dock->view(m_dock->current()));
    return view && view->isDrawable() ? view : nullptr;
}

void MainWindow::setupDrawingDraft()
{
    m_viewDraft = new DraftTool(this);
    connect(m_viewDraft, &DraftTool::previewChanged, this, [this] {
        if (DrawingView* view = draftingView(); view && isDraftTool(m_tool))
            view->setPreview(m_viewDraft->preview());
    });
    connect(m_viewDraft, &DraftTool::rejected, this, [this](const QString& why) { m_status->showMessage(why); });
    connect(m_viewDraft, &DraftTool::shapeFinished, this,
        [this](const QString& kind, const QVector<QPointF>& points, bool closed) {
            QJsonObject options = draftOptions(kind);
            if (kind == QLatin1String("polyline") || kind == QLatin1String("spline"))
                options.insert("closed", closed);
            if (DrawingView* view = draftingView())
                addViewAnnotation(view->guid(), kind, points, QString(), options);
        });
}

void MainWindow::connectDrawingDraft(DrawingView* view)
{
    connect(view, &DrawingView::viewPointMoved, this, [this, view](QPointF p, double pixel, Qt::KeyboardModifiers mods) {
        viewToolPointer(view, p, pixel * kSnapPixels, mods, false);
    });
    connect(view, &DrawingView::viewPointClicked, this, [this, view](QPointF p, double pixel, Qt::KeyboardModifiers mods) {
        viewToolPointer(view, p, pixel * kSnapPixels, mods, true);
    });
    connect(view, &DrawingView::drawingConfirmed, this, [this] { m_viewDraft->finish(); });
    connect(view, &DrawingView::drawingEnded, this, [this, view] {
        if (!m_viewOffset.isEmpty()) {
            m_viewOffset.clear();
            view->setDrawingMode(false);
            m_status->clearMessage();
        } else if (m_viewDraft->isDrawing()) {
            m_viewDraft->escape();
        } else if (m_viewBoundary) {
            m_viewBoundary.reset();
            view->setPreview({});
            showViewToolHint();
        } else if (!m_viewPoints.isEmpty()) {
            m_viewPoints.clear();
            view->setPreview({});
            showViewToolHint();
        } else {
            setTool(Tool::None);
        }
    });
    connect(view, &DrawingView::lengthKeyTyped, this, [this](const QString& text) {
        if (m_lengthInput->isHidden() || m_toolOptions->isHidden())
            return;
        m_lengthInput->setFocus();
        m_lengthInput->insert(text);
    });
    connect(view, &DrawingView::markSelected, this, [this, view](const QString& guid) {
        view->setSelectedMark(guid);
        setSelection(guid.isEmpty() ? QStringList() : QStringList{guid});
    });
    connect(view, &DrawingView::markMoved, this, [this](const QString& guid, QPointF delta) {
        const QJsonObject r = bridge("move_view_annotations", {QStringLiteral("[\"%1\"]").arg(guid), QString::number(delta.x(), 'g', 17),
            QString::number(delta.y(), 'g', 17)});
        if (!r.value("ok").toBool())
            m_status->showMessage(tr("Could not move it: %1").arg(r.value("error").toString()));
        afterEdit(r);
    });
    connect(view, &DrawingView::markPointsEdited, this,
        [this](const QString& guid, const QVector<QPointF>& points, const QVector<double>& bulges) {
            QJsonArray arcs;
            for (double b : bulges)
                arcs.append(b);
            editView("set_view_points", {guid, compact(points),
                bulges.isEmpty() ? QString() : QString::fromUtf8(QJsonDocument(arcs).toJson(QJsonDocument::Compact))},
                tr("Could not change it: %1"));
        });
    connect(view, &DrawingView::markMenuRequested, this, [this, view](const QString& guid, QPoint global, int point) {
        showMarkMenu(view, guid, global, point);
    });
    connect(view, &DrawingView::markEditRequested, this, [this](const QString& guid) {
        const QJsonObject props = bridge("properties", {guid});
        const QJsonObject data = props.value("psets").toObject().value("KIMBIM_Annotation").toObject();
        const QString kind = data.value("Kind").toString();
        if (kind != QLatin1String("text") && kind != QLatin1String("leader") && kind != QLatin1String("dimension"))
            return;
        bool ok = false;
        const QString text = QInputDialog::getText(this, tr("Edit text"), tr("Text:"), QLineEdit::Normal,
            data.value("Text").toString(), &ok);
        if (!ok)
            return;
        const QJsonObject r = bridge("set_annotation_text", {guid, text.trimmed()});
        if (!r.value("ok").toBool())
            m_status->showMessage(tr("Could not change it: %1").arg(r.value("error").toString()));
        afterEdit(r);
    });
}

bool MainWindow::startViewTool(Tool tool)
{
    DrawingView* view = draftingView();
    if (!view || !isViewTool(tool))
        return false;
    m_viewPoints.clear();
    if (isDraftTool(tool)) {
        m_viewDraft->setMode(m_draftTool->mode()); // startDraftTool chose it from the options
        const bool project = m_prefs.typedLengthUnit() == QLatin1String("project");
        m_viewDraft->setLengthFactor(project ? units::metresPer(units::projectUnit()) : 1.0);
    }
    if (tool == Tool::Tag)
        m_tagShape->setVisible(false); // a tag on a view is plain text
    refreshViewSnaps(view);
    view->adoptStrip(m_toolOptions);
    view->setDrawingMode(true);
    view->setFocus();
    showViewToolHint();
    return true;
}

void MainWindow::showViewToolHint()
{
    m_status->showMessage(m_tool == Tool::Text ? tr("Text: click where the label goes")
            : m_tool == Tool::Dimension        ? tr("Dimension: click the first point to measure")
            : m_tool == Tool::Leader           ? tr("Leader: click what it points at")
            : m_tool == Tool::Tag              ? tr("Tag: click a door, window, wall, room or other element")
            : m_tool == Tool::Trim ? (m_viewBoundary ? tr("Trim/extend: click the lines to trim or extend, on the side to keep (Esc: new boundary)")
                                                     : tr("Trim/extend: click the line to trim to"))
                                               : m_viewDraft->hint());
}

void MainWindow::refreshViewSnaps(DrawingView* view)
{
    QVector<SnapPoint> points;
    for (const auto& [p, middle] : view->snapPoints())
        points.append({p, middle ? Snap::Midpoint : Snap::Endpoint, {}});
    m_viewDraft->snapper().setPoints(points);
}

void MainWindow::viewToolPointer(DrawingView* view, QPointF p, double tolerance, Qt::KeyboardModifiers mods, bool click)
{
    if (!m_viewOffset.isEmpty()) { // D401: where the parallel copy goes
        const QString guid = m_viewOffset;
        if (click && editView("offset_view_annotation", {guid, num(p.x()), num(p.y())}, tr("Could not copy it: %1"))) {
            m_viewOffset.clear();
            view->setDrawingMode(false);
            m_status->clearMessage();
        }
        return;
    }
    if (m_tool == Tool::Trim) {
        if (!click)
            return;
        if (!m_viewBoundary) {
            m_viewBoundary = view->lineAt(p, tolerance);
            if (m_viewBoundary)
                view->setPreview({{m_viewBoundary->p1(), m_viewBoundary->p2()}});
            showViewToolHint();
            return;
        }
        const QString line = view->markAt(view->viewToWidget(p));
        if (line.isEmpty()) {
            m_status->showMessage(tr("Click a line drawn on this drawing"));
            return;
        }
        if (editView("trim_view_annotation", {line, num(p.x()), num(p.y()), num(m_viewBoundary->x1()),
                num(m_viewBoundary->y1()), num(m_viewBoundary->x2()), num(m_viewBoundary->y2())}, tr("Could not trim it: %1")))
            showViewToolHint();
        return;
    }
    if (m_tool == Tool::Tag) {
        const bool leader = m_tagLeader && m_tagLeader->isChecked();
        if (!click) {
            if (!m_viewPoints.isEmpty())
                view->setPreview({{m_viewPoints.first(), p}});
            return;
        }
        if (leader && m_viewPoints.isEmpty()) {
            m_viewPoints = {p};
            m_status->showMessage(tr("Tag: click where the tag goes"));
            return;
        }
        const QPointF on = m_viewPoints.isEmpty() ? p : m_viewPoints.first();
        QJsonObject o;
        if (m_tagStyle && !m_tagStyle->currentData().toString().isEmpty())
            o.insert("style", m_tagStyle->currentData().toString());
        if (leader)
            o.insert("at", QJsonArray{p.x(), p.y()});
        m_viewPoints.clear();
        view->setPreview({});
        if (editView("tag_on_view", {view->guid(), num(on.x()), num(on.y()), compact(o)}, tr("Could not tag it: %1")))
            showViewToolHint();
        return;
    }
    if (m_tool == Tool::Fill && click && (mods & Qt::AltModifier) && !m_viewDraft->isDrawing()) { // the space around the click
        if (editView("fill_view_at", {view->guid(), num(p.x()), num(p.y()), compact(draftOptions(QStringLiteral("fill")))},
                tr("Could not draw it: %1")))
            m_status->showMessage(m_viewDraft->hint());
        return;
    }
    if (isDraftTool(m_tool)) {
        m_viewDraft->setTolerance(tolerance);
        m_viewDraft->setOrtho(mods & Qt::ShiftModifier);
        if (click)
            m_viewDraft->click(p);
        else
            m_viewDraft->move(p);
        if (m_viewDraft->isDrawing() && m_viewDraft->hover()) {
            const QPointF d = *m_viewDraft->hover() - m_viewDraft->points().last();
            m_status->showMessage(tr("Length %1").arg(formatLength(std::hypot(d.x(), d.y()))));
        } else {
            m_status->showMessage(m_viewDraft->hint());
        }
        return;
    }
    const QPointF* from = m_tool == Tool::Dimension && m_viewPoints.size() == 1 ? &m_viewPoints.first() : nullptr;
    const QPointF at = m_viewDraft->snapper().snap(p, tolerance, from, mods & Qt::ShiftModifier).point;
    QVector<QPointF> points = m_viewPoints;
    points << at;
    if (!click) { // a line to the pointer; a dimension's two points stay marked
        if (points.size() >= 2)
            view->setPreview({points});
        return;
    }
    const auto ask = [this](const QString& title) {
        bool ok = false;
        const QString text = m_quiet ? title : QInputDialog::getText(this, title, tr("Text:"), QLineEdit::Normal, QString(), &ok);
        return ok || m_quiet ? text.trimmed() : QString();
    };
    if (m_tool == Tool::Text) {
        if (const QString text = ask(tr("Text label")); !text.isEmpty())
            addViewAnnotation(view->guid(), QStringLiteral("text"), {at}, text);
    } else if (m_tool == Tool::Leader && points.size() == 2) {
        m_viewPoints.clear();
        if (const QString text = ask(tr("Leader")); !text.isEmpty())
            addViewAnnotation(view->guid(), QStringLiteral("leader"), points, text);
        view->setPreview({});
        showViewToolHint();
    } else if (m_tool == Tool::Dimension && points.size() >= 3 && !(mods & Qt::ShiftModifier)) {
        m_viewPoints.clear();
        addViewAnnotation(view->guid(), QStringLiteral("dimension"), points, QString());
        view->setPreview({});
        showViewToolHint();
    } else { // the next point; Shift+click adds one more to a dimension chain
        m_viewPoints = points;
        m_status->showMessage(m_tool == Tool::Leader ? tr("Leader: click where its text goes")
                : points.size() == 1 ? tr("Dimension: click the second point")
                                     : tr("Dimension: click where the dimension line goes (Shift+click: another point)"));
    }
}

bool MainWindow::addViewAnnotation(const QString& drawing, const QString& kind, const QVector<QPointF>& points,
    const QString& text, const QJsonObject& options)
{
    return editView("add_view_annotation", {drawing, kind, compact(points), text, compact(options)},
        tr("Could not draw it: %1"));
}

bool MainWindow::editView(const char* fn, const QStringList& args, const QString& failed)
{
    const QJsonObject r = bridge(fn, args);
    if (!r.value("ok").toBool()) {
        m_status->showMessage(failed.arg(r.value("error").toString()));
        return false;
    }
    afterEdit(r);
    return true;
}

// ---------------------------------------------------------------- D401

void MainWindow::startViewOffset(DrawingView* view, const QString& guid)
{
    setTool(Tool::None);
    m_viewOffset = guid;
    view->setDrawingMode(true);
    view->setFocus();
    m_status->showMessage(tr("Offset: click where the copy goes (Esc cancels)"));
}

void MainWindow::showMarkMenu(DrawingView* view, const QString& guid, QPoint global, int point)
{
    const auto it = std::find_if(view->marks().cbegin(), view->marks().cend(), [&](const auto& m) { return m.guid == guid; });
    if (it == view->marks().cend())
        return;
    const DrawingView::Mark mark = *it;
    const bool note = mark.kind == QLatin1String("text") || mark.kind == QLatin1String("leader") || mark.kind == QLatin1String("dimension");
    QMenu menu(this);
    if (note)
        connect(menu.addAction(tr("Edit text...")), &QAction::triggered, this, [view, guid] { emit view->markEditRequested(guid); });
    else
        connect(menu.addAction(tr("&Offset...")), &QAction::triggered, this, [this, view, guid] { startViewOffset(view, guid); });
    if (point >= 0 && DrawingView::hasMiddles(mark) && mark.points.size() > (mark.closed ? 3 : 2))
        connect(menu.addAction(tr("Delete point")), &QAction::triggered, this, [view, mark, point] {
            QVector<QPointF> points = mark.points;
            points.remove(point);
            QVector<double> bulges = mark.bulges;
            if (!bulges.isEmpty()) { // the two edges at the point become one straight edge
                const int before = (point + int(bulges.size()) - 1) % int(bulges.size());
                if (mark.closed || point > 0)
                    bulges[before] = 0.0;
                bulges.remove(std::min(point, int(bulges.size()) - 1));
            }
            emit view->markPointsEdited(mark.guid, points, bulges);
        });
    if (mark.kind == QLatin1String("fill"))
        connect(menu.addAction(tr("Apply to wall...")), &QAction::triggered, this, [this, guid] { applyFillDialog(guid); });
    menu.addSeparator();
    connect(menu.addAction(tr("Delete")), &QAction::triggered, this, [this, guid] {
        editView("delete_view_annotations", {QStringLiteral("[\"%1\"]").arg(guid)}, tr("Could not change it: %1"));
    });
    menu.exec(global);
}

QStringList MainWindow::buildingMaterialNames()
{
    QStringList names;
    for (const QJsonValue& v : bridge("materials_state").value("materials").toArray())
        if (const QString name = v.toObject().value("name").toString(); !name.isEmpty())
            names << name;
    return names;
}

void MainWindow::applyFillDialog(const QString& fill)
{
    const QStringList names = buildingMaterialNames();
    if (names.isEmpty()) {
        showError(tr("Apply to wall"), tr("Add a building material first (Graphics > Materials)."));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Apply to wall"));
    auto* form = new QFormLayout(&dialog);
    auto* material = new QComboBox;
    material->addItems(names);
    material->setCurrentText(m_fillMaterial);
    auto* thickness = new QDoubleSpinBox;
    thickness->setRange(0.5, 500.0);
    thickness->setDecimals(1);
    thickness->setSuffix(QStringLiteral(" mm"));
    thickness->setValue(m_fillThickness);
    form->addRow(tr("Material:"), material);
    form->addRow(tr("Thickness:"), thickness);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    form->addRow(buttons);
    if (dialog.exec() != QDialog::Accepted)
        return;
    m_fillMaterial = material->currentText();
    m_fillThickness = thickness->value();
    editView("apply_fill", {fill, m_fillMaterial, num(m_fillThickness / 1000.0)}, tr("Could not apply it: %1"));
}

void MainWindow::redrawView(DrawingView* view, const QString& key)
{
    const QJsonObject r = bridge("redraw_view_drawing", {view->guid()});
    if (!r.value("ok").toBool())
        return; // not generated for this state yet: the next generation shows them
    view->setSvg(r.value("svg").toString().toUtf8());
    view->setDrawnKey(key);
    QVector<DrawingView::Mark> marks;
    for (const auto& v : bridge("view_annotations", {view->guid()}).value("annotations").toArray()) {
        DrawingView::Mark mark{v.toObject().value("guid").toString(), {}};
        for (const auto& c : v.toObject().value("curves").toArray()) {
            QVector<QPointF> curve;
            for (const auto& q : c.toArray())
                curve << QPointF(q.toArray().at(0).toDouble(), q.toArray().at(1).toDouble());
            mark.curves << curve;
        }
        const QJsonObject o = v.toObject();
        mark.kind = o.value("kind").toString();
        mark.closed = o.value("closed").toBool();
        if (mark.kind != QLatin1String("text"))
            for (const auto& q : o.value("points").toArray())
                mark.points << QPointF(q.toArray().at(0).toDouble(), q.toArray().at(1).toDouble());
        for (const auto& b : o.value("bulges").toArray())
            mark.bulges << b.toDouble();
        marks << mark;
    }
    view->setMarks(marks);
    if (view == draftingView() && isViewTool(m_tool))
        refreshViewSnaps(view); // the new element's points snap from now on
}

} // namespace kimbim
