// SPDX-License-Identifier: GPL-3.0-or-later
#include "ConstructionPanel.h"

#include "Icons.h"

#include <QAction>
#include <QComboBox>
#include <QDateEdit>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QLineEdit>
#include <QLocale>
#include <QMetaProperty>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QScrollBar>
#include <QSlider>
#include <QSpinBox>
#include <QSplitter>
#include <QStyledItemDelegate>
#include <QTimer>
#include <QToolBar>
#include <QToolButton>
#include <QTreeWidget>
#include <QVBoxLayout>

#include <algorithm>
#include <cmath>

namespace kimbim {

namespace {

enum Column { Number, Name, Kind, Days, Start, Finish, After, Elements, ColumnCount };
constexpr int IdRole = Qt::UserRole + 1;
constexpr int SummaryRole = Qt::UserRole + 2;
constexpr int KindRole = Qt::UserRole + 3;
constexpr double kMinDay = 0.05, kMaxDay = 60.0;
constexpr int kEdge = 5; // pixels at a bar's end that change its finish

const QStringList& kinds()
{
    static const QStringList all{"construct", "demolish", "temporary", "work"};
    return all;
}

QString kindText(const QString& kind)
{
    if (kind == QLatin1String("demolish"))
        return ConstructionPanel::tr("Demolish");
    if (kind == QLatin1String("temporary"))
        return ConstructionPanel::tr("Temporary");
    if (kind == QLatin1String("work"))
        return ConstructionPanel::tr("Work");
    return ConstructionPanel::tr("Build");
}

QDate isoDate(const QJsonValue& v)
{
    return QDate::fromString(v.toString(), Qt::ISODate);
}

// The table's editors: a list for the kind, a calendar for the dates. A task that holds others has only a number and a name.
class TaskDelegate : public QStyledItemDelegate {
public:
    using QStyledItemDelegate::QStyledItemDelegate;

    QWidget* createEditor(QWidget* parent, const QStyleOptionViewItem& option, const QModelIndex& index) const override
    {
        const bool summary = index.siblingAtColumn(Number).data(SummaryRole).toBool();
        if (index.column() == Elements || (summary && index.column() != Number && index.column() != Name))
            return nullptr;
        if (index.column() == Kind) {
            auto* box = new QComboBox(parent);
            for (const QString& k : kinds())
                box->addItem(kindText(k), k);
            return box;
        }
        if (index.column() == Start || index.column() == Finish) {
            auto* edit = new QDateEdit(parent);
            edit->setCalendarPopup(true);
            return edit;
        }
        if (index.column() == Days) {
            auto* box = new QSpinBox(parent);
            box->setRange(0, 20000);
            return box;
        }
        return new QLineEdit(parent);
        Q_UNUSED(option);
    }

    void setEditorData(QWidget* editor, const QModelIndex& index) const override
    {
        if (auto* box = qobject_cast<QComboBox*>(editor))
            box->setCurrentIndex(int(kinds().indexOf(index.data(KindRole).toString())));
        else
            QStyledItemDelegate::setEditorData(editor, index);
    }

    void setModelData(QWidget* editor, QAbstractItemModel* model, const QModelIndex& index) const override
    {
        if (auto* box = qobject_cast<QComboBox*>(editor)) {
            if (box->currentData() != index.data(KindRole))
                model->setData(index, box->currentData(), KindRole);
            return;
        }
        // leaving an editor without a change is not an edit
        const QVariant before = index.data(Qt::EditRole);
        const QVariant now = editor->property(editor->metaObject()->userProperty().name());
        if (now != before)
            QStyledItemDelegate::setModelData(editor, model, index);
    }
};

} // namespace

QColor constructionColour(const QString& kind)
{
    if (kind == QLatin1String("demolish"))
        return QColor(0xc8, 0x28, 0x28);
    if (kind == QLatin1String("temporary"))
        return QColor(0xeb, 0xa0, 0x1e);
    if (kind == QLatin1String("work"))
        return QColor(0x46, 0x82, 0xd2);
    return QColor(0x3c, 0xaa, 0x5a);
}

// ---------------------------------------------------------------- the chart

GanttChart::GanttChart(QTreeWidget* table, QWidget* parent)
    : QAbstractScrollArea(parent)
    , m_table(table)
{
    setObjectName(QStringLiteral("ganttChart"));
    setFrameShape(table->frameShape());
    setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff); // the table's
    viewport()->setMouseTracking(true);
    connect(table->verticalScrollBar(), &QScrollBar::valueChanged, viewport(), qOverload<>(&QWidget::update));
    connect(table, &QTreeWidget::itemExpanded, viewport(), [this] { viewport()->update(); });
    connect(table, &QTreeWidget::itemCollapsed, viewport(), [this] { viewport()->update(); });
    connect(table, &QTreeWidget::itemSelectionChanged, viewport(), qOverload<>(&QWidget::update));
}

void GanttChart::setTasks(const QJsonArray& tasks, const QJsonArray& workdays, const QJsonArray& holidays)
{
    QHash<QString, QTreeWidgetItem*> items;
    for (QTreeWidgetItemIterator it(m_table); *it; ++it)
        items.insert((*it)->data(Number, IdRole).toString(), *it);
    m_bars.clear();
    m_index.clear();
    QDate first, last;
    for (const auto& v : tasks) {
        const QJsonObject t = v.toObject();
        Bar bar{t, isoDate(t.value("start")), isoDate(t.value("finish")), items.value(t.value("id").toString())};
        if (!bar.start.isValid() || !bar.finish.isValid())
            continue;
        first = first.isValid() ? std::min(first, bar.start) : bar.start;
        last = last.isValid() ? std::max(last, bar.finish) : bar.finish;
        m_index.insert(t.value("id").toString(), int(m_bars.size()));
        m_bars.append(bar);
    }
    m_works.fill(false);
    for (const auto& d : workdays)
        if (d.toInt() >= 1 && d.toInt() <= 7)
            m_works[d.toInt()] = true;
    m_holidays.clear();
    for (const auto& d : holidays)
        m_holidays.insert(isoDate(d));
    m_first = first.isValid() ? first.addDays(-1) : QDate();
    m_last = last.isValid() ? last.addDays(2) : QDate();
    m_drag = Drag::None;
    if (m_fitted)
        fit();
    updateScroll();
    viewport()->update();
}

void GanttChart::setDate(const QDate& date)
{
    if (date == m_date)
        return;
    m_date = date;
    if (date.isValid() && m_first.isValid() && m_drag == Drag::None) { // keep the day in sight while it plays
        const double x = xOf(date);
        if (x < 0 || x > viewport()->width() - 20)
            horizontalScrollBar()->setValue(int(m_first.daysTo(date) * m_dayWidth) - viewport()->width() / 5);
    }
    viewport()->update();
}

void GanttChart::fit()
{
    m_fitted = true;
    if (m_first.isValid())
        m_dayWidth = std::clamp(double(viewport()->width()) / std::max<qint64>(1, m_first.daysTo(m_last)), kMinDay, 24.0);
    updateScroll();
    viewport()->update();
}

int GanttChart::headerHeight() const
{
    return m_table->header()->height();
}

double GanttChart::xOf(const QDate& date) const
{
    return m_first.daysTo(date) * m_dayWidth - horizontalScrollBar()->value();
}

QDate GanttChart::dateAt(int x) const
{
    return m_first.isValid() ? m_first.addDays(qint64(std::floor((x + horizontalScrollBar()->value()) / m_dayWidth))) : QDate();
}

void GanttChart::updateScroll()
{
    const int width = m_first.isValid() ? int(std::ceil(m_first.daysTo(m_last) * m_dayWidth)) : 0;
    horizontalScrollBar()->setRange(0, std::max(0, width - viewport()->width()));
    horizontalScrollBar()->setPageStep(viewport()->width());
    horizontalScrollBar()->setSingleStep(std::max(1, int(m_dayWidth)));
}

void GanttChart::setDayWidth(double width, double keepX)
{
    const double day = (keepX + horizontalScrollBar()->value()) / m_dayWidth;
    m_dayWidth = std::clamp(width, kMinDay, kMaxDay);
    m_fitted = false;
    updateScroll();
    horizontalScrollBar()->setValue(int(std::lround(day * m_dayWidth - keepX)));
    viewport()->update();
}

QRectF GanttChart::barOf(const Bar& bar, int shiftStart, int shiftFinish) const
{
    const QRect row = bar.item ? m_table->visualItemRect(bar.item) : QRect();
    if (row.isEmpty())
        return {};
    const bool milestone = bar.task.value("days").toInt() == 0;
    const double top = row.top() + headerHeight(), h = row.height();
    const double left = xOf(bar.start.addDays(shiftStart));
    if (milestone) {
        const double r = h * 0.32, x = left + m_dayWidth / 2;
        return QRectF(x - r, top + h / 2 - r, 2 * r, 2 * r);
    }
    const double right = std::max(left + 2.0, xOf(bar.finish.addDays(shiftFinish + 1)));
    const bool summary = bar.task.value("summary").toBool();
    return QRectF(left, top + h * (summary ? 0.35 : 0.2), right - left, h * (summary ? 0.3 : 0.6));
}

QRect GanttChart::barRect(const QString& task) const
{
    const int i = m_index.value(task, -1);
    return i < 0 ? QRect() : barOf(m_bars[i]).toAlignedRect();
}

const GanttChart::Bar* GanttChart::barAt(const QPoint& pos, Drag* part) const
{
    if (pos.y() < headerHeight())
        return nullptr;
    for (const Bar& bar : m_bars) {
        const QRectF r = barOf(bar);
        if (r.isEmpty() || !r.adjusted(-3, -3, 3, 3).contains(pos))
            continue;
        const bool milestone = bar.task.value("days").toInt() == 0;
        if (part)
            *part = !milestone && r.right() - pos.x() <= kEdge && r.width() > 2 * kEdge ? Drag::Finish : Drag::Move;
        return &bar;
    }
    return nullptr;
}

void GanttChart::paintHeader(QPainter& p) const
{
    const int h = headerHeight(), width = viewport()->width();
    p.fillRect(0, 0, width, h, palette().button());
    p.setPen(palette().color(QPalette::Mid));
    p.drawLine(0, h - 1, width, h - 1);
    if (!m_first.isValid())
        return;
    // the finest of days, weeks, months, quarters and years whose names fit
    const QFontMetrics fm = p.fontMetrics();
    const QLocale locale;
    const auto next = [&](const QDate& d, int unit) {
        switch (unit) {
        case 0: return d.addDays(1);
        case 1: return d.addDays(8 - d.dayOfWeek());
        case 2: return QDate(d.year(), d.month(), 1).addMonths(1);
        case 3: return QDate(d.year(), (d.month() - 1) / 3 * 3 + 1, 1).addMonths(3);
        default: return QDate(d.year() + 1, 1, 1);
        }
    };
    const int need = fm.horizontalAdvance(QStringLiteral("00 MMM")) + 8;
    const double days[] = {1, 7, 30, 91, 365};
    int unit = 0;
    while (unit < 4 && days[unit] * m_dayWidth < (unit == 0 ? fm.horizontalAdvance(QStringLiteral("00")) + 6 : need))
        ++unit;
    for (QDate d = dateAt(0); d.isValid() && xOf(d) < width && d < m_last.addYears(2); d = next(d, unit)) {
        const double x = std::max(0.0, xOf(d));
        QString text;
        if (unit == 0)
            text = d.day() == 1 || d == dateAt(0) ? locale.toString(d, QStringLiteral("d MMM")) : QString::number(d.day());
        else if (unit == 1)
            text = locale.toString(d, QStringLiteral("d MMM"));
        else if (unit == 4)
            text = QString::number(d.year());
        else
            text = d.month() == 1 || d == dateAt(0) ? locale.toString(d, QStringLiteral("MMM yyyy"))
                                                    : locale.toString(d, QStringLiteral("MMM"));
        const QRectF cell(x + 3, 0, xOf(next(d, unit)) - x - 3, h - 1);
        p.setPen(palette().color(QPalette::Mid));
        p.drawLine(QPointF(x, h * 0.45), QPointF(x, h - 1));
        if (cell.width() + 2 < fm.horizontalAdvance(text))
            text = unit == 0 ? QString::number(d.day()) : unit >= 2 && unit < 4 ? locale.toString(d, QStringLiteral("MMM")) : text;
        if (cell.width() + 2 >= fm.horizontalAdvance(text)) {
            p.setPen(palette().color(QPalette::ButtonText));
            p.drawText(cell, Qt::AlignVCenter | Qt::AlignLeft, text);
        }
    }
}

void GanttChart::paintEvent(QPaintEvent*)
{
    QPainter p(viewport());
    p.setRenderHint(QPainter::Antialiasing);
    const int top = headerHeight(), width = viewport()->width(), height = viewport()->height();
    p.fillRect(viewport()->rect(), palette().base());
    if (m_first.isValid()) {
        p.save();
        p.setClipRect(0, top, width, height - top);
        if (m_dayWidth >= 3) { // the days off
            QColor off = palette().color(QPalette::Text);
            off.setAlpha(18);
            for (QDate d = dateAt(0); xOf(d) < width; d = d.addDays(1))
                if (!m_works[d.dayOfWeek()] || m_holidays.contains(d))
                    p.fillRect(QRectF(xOf(d), top, m_dayWidth, height - top), off);
        }
        QColor chosen = palette().color(QPalette::Highlight);
        chosen.setAlpha(45);
        for (const Bar& bar : m_bars)
            if (bar.item && bar.item->isSelected())
                if (const QRect row = m_table->visualItemRect(bar.item); !row.isEmpty())
                    p.fillRect(0, row.top() + top, width, row.height(), chosen);

        const QColor ink = palette().color(QPalette::Text);
        QColor line = ink;
        line.setAlpha(120);
        const auto shifts = [this](const Bar& bar) {
            const bool mine = m_dragDays && bar.task.value("id").toString() == m_dragTask;
            return std::pair{mine && m_drag == Drag::Move ? m_dragDays : 0, mine ? m_dragDays : 0};
        };
        for (const Bar& bar : m_bars) { // the links, under the bars
            const QRectF to = barOf(bar, shifts(bar).first, shifts(bar).second);
            for (const auto& v : bar.task.value("predecessors").toArray()) {
                const QJsonObject link = v.toObject();
                const int i = m_index.value(link.value("id").toString(), -1);
                const QRectF from = i < 0 ? QRectF() : barOf(m_bars[i], shifts(m_bars[i]).first, shifts(m_bars[i]).second);
                if (from.isEmpty() || to.isEmpty())
                    continue;
                const QString type = link.value("link").toString();
                const bool leaveEnd = type.startsWith(QLatin1Char('F')), reachEnd = type.endsWith(QLatin1Char('F'));
                const QPointF a(leaveEnd ? from.right() : from.left(), from.center().y());
                const QPointF b(reachEnd ? to.right() : to.left(), to.center().y());
                const double out = a.x() + (leaveEnd ? 5 : -5);
                const double in = b.x() + (reachEnd ? 7 : -7);
                const bool direct = leaveEnd == reachEnd ? true : leaveEnd ? in >= out : in <= out;
                const double middle = a.y() < b.y() ? from.bottom() + (from.top() - from.bottom()) * -0.3
                                                    : from.top() - from.height() * 0.3;
                QPainterPath path(a);
                if (direct) {
                    const double x = leaveEnd == reachEnd ? (leaveEnd ? std::max(out, in) : std::min(out, in)) : out;
                    path.lineTo(x, a.y());
                    path.lineTo(x, b.y());
                } else {
                    path.lineTo(out, a.y());
                    path.lineTo(out, middle);
                    path.lineTo(in, middle);
                    path.lineTo(in, b.y());
                }
                path.lineTo(b);
                p.setPen(QPen(line, 1));
                p.setBrush(Qt::NoBrush);
                p.drawPath(path);
                const double s = reachEnd ? 4 : -4;
                p.setBrush(line);
                p.drawPolygon(QPolygonF{b, b + QPointF(s, -3), b + QPointF(s, 3)});
            }
        }
        for (const Bar& bar : m_bars) {
            const QRectF r = barOf(bar, shifts(bar).first, shifts(bar).second);
            if (r.isEmpty())
                continue;
            const QColor colour = constructionColour(bar.task.value("kind").toString());
            if (bar.task.value("summary").toBool()) {
                p.setPen(Qt::NoPen);
                p.setBrush(ink);
                p.drawRect(r);
                for (const double x : {r.left(), r.right()}) {
                    const double s = x == r.left() ? 5 : -5;
                    p.drawPolygon(QPolygonF{QPointF(x, r.top()), QPointF(x, r.bottom() + 4), QPointF(x + s, r.bottom())});
                }
                continue;
            }
            const bool critical = bar.task.value("critical").toBool();
            p.setPen(critical ? QPen(ink, 1.6) : QPen(colour.darker(130), 1));
            p.setBrush(colour);
            if (bar.task.value("days").toInt() == 0)
                p.drawPolygon(QPolygonF{QPointF(r.center().x(), r.top()), QPointF(r.right(), r.center().y()),
                    QPointF(r.center().x(), r.bottom()), QPointF(r.left(), r.center().y())});
            else
                p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 2, 2);
        }
        p.restore();
    }
    paintHeader(p);
    if (m_date.isValid() && m_first.isValid()) {
        const double x = xOf(m_date) + m_dayWidth / 2;
        p.setPen(QPen(palette().color(QPalette::Highlight), 2));
        p.drawLine(QPointF(x, 2), QPointF(x, height));
    }
}

void GanttChart::resizeEvent(QResizeEvent* event)
{
    QAbstractScrollArea::resizeEvent(event);
    if (m_fitted)
        fit();
    updateScroll();
}

void GanttChart::scrollContentsBy(int, int)
{
    viewport()->update();
}

void GanttChart::mousePressEvent(QMouseEvent* event)
{
    if (event->button() != Qt::LeftButton || !m_first.isValid())
        return;
    const QPoint pos = event->position().toPoint();
    if (pos.y() < headerHeight()) {
        m_drag = Drag::Date;
        emit dateClicked(dateAt(pos.x()));
        return;
    }
    Drag part = Drag::None;
    if (const Bar* bar = barAt(pos, &part)) {
        m_table->setCurrentItem(bar->item);
        if (!bar->task.value("summary").toBool()) {
            m_drag = part;
            m_dragTask = bar->task.value("id").toString();
            m_dragFrom = pos;
            m_dragDays = 0;
        }
    } else if (QTreeWidgetItem* item = m_table->itemAt(4, pos.y() - headerHeight())) {
        m_table->setCurrentItem(item);
    }
}

void GanttChart::mouseMoveEvent(QMouseEvent* event)
{
    const QPoint pos = event->position().toPoint();
    if (m_drag == Drag::Date) {
        emit dateClicked(dateAt(std::clamp(pos.x(), 0, viewport()->width() - 1)));
        return;
    }
    if (m_drag == Drag::None) {
        Drag part = Drag::None;
        const Bar* bar = barAt(pos, &part);
        const bool can = bar && !bar->task.value("summary").toBool();
        viewport()->setCursor(!can ? Qt::ArrowCursor : part == Drag::Finish ? Qt::SizeHorCursor : Qt::OpenHandCursor);
        return;
    }
    int days = int(std::lround((pos.x() - m_dragFrom.x()) / m_dayWidth));
    if (m_drag == Drag::Finish) {
        const Bar& bar = m_bars[m_index.value(m_dragTask)];
        days = std::max(days, -int(bar.start.daysTo(bar.finish)));
    }
    if (days != m_dragDays) {
        m_dragDays = days;
        viewport()->update();
    }
}

void GanttChart::mouseReleaseEvent(QMouseEvent* event)
{
    if (event->button() != Qt::LeftButton)
        return;
    const Drag drag = m_drag;
    const int days = m_dragDays, i = m_index.value(m_dragTask, -1);
    const QString task = m_dragTask;
    m_drag = Drag::None;
    m_dragDays = 0;
    m_dragTask.clear();
    viewport()->update();
    if (!days || i < 0)
        return;
    if (drag == Drag::Move)
        emit taskMoved(task, m_bars[i].start.addDays(days));
    else if (drag == Drag::Finish)
        emit taskResized(task, m_bars[i].finish.addDays(days));
}

void GanttChart::wheelEvent(QWheelEvent* event)
{
    const QPoint delta = event->angleDelta();
    if (event->modifiers() & Qt::ControlModifier) {
        setDayWidth(m_dayWidth * std::pow(1.0015, delta.y()), event->position().x());
    } else if (std::abs(delta.x()) > std::abs(delta.y()) || event->modifiers() & Qt::ShiftModifier) {
        QScrollBar* bar = horizontalScrollBar();
        bar->setValue(bar->value() - (delta.x() ? delta.x() : delta.y()) / 2);
    } else {
        QScrollBar* bar = m_table->verticalScrollBar();
        bar->setValue(bar->value() - (event->pixelDelta().isNull() ? delta.y() / 40 * std::max(1, bar->singleStep())
                                                                   : event->pixelDelta().y()));
    }
    event->accept();
}

// ---------------------------------------------------------------- the panel

ConstructionPanel::ConstructionPanel(QWidget* parent)
    : QWidget(parent)
{
    setObjectName(QStringLiteral("constructionPanel"));
    auto* layout = new QVBoxLayout(this);
    layout->setContentsMargins(0, 0, 0, 0);
    layout->setSpacing(0);

    auto* bar = new QToolBar(this);
    bar->setToolButtonStyle(Qt::ToolButtonTextOnly);
    const auto command = [this, bar](const QString& text, const char* name, const QString& tip = QString()) {
        QAction* a = bar->addAction(text);
        a->setObjectName(QLatin1String(name));
        if (!tip.isEmpty())
            a->setToolTip(tip);
        return a;
    };
    connect(command(tr("Add task"), "constructionAdd"), &QAction::triggered, this, &ConstructionPanel::addRequested);
    m_delete = command(tr("Delete"), "constructionDelete");
    connect(m_delete, &QAction::triggered, this, [this] { emit deleteRequested(selectedTasks()); });
    m_outdent = command(QStringLiteral("←"), "constructionOutdent", tr("Out of its group"));
    connect(m_outdent, &QAction::triggered, this, [this] {
        const QJsonObject t = m_byId.value(selectedTasks().value(0));
        const QString above = m_byId.value(t.value("parent").toString()).value("parent").toString();
        emit changeRequested(t.value("id").toString(), QJsonObject{{"parent", above}});
    });
    m_indent = command(QStringLiteral("→"), "constructionIndent", tr("Into the task above"));
    connect(m_indent, &QAction::triggered, this, [this] {
        QTreeWidgetItem* item = m_table->currentItem();
        QTreeWidgetItem* parent = item ? item->parent() : nullptr;
        const int row = parent ? parent->indexOfChild(item) : m_table->indexOfTopLevelItem(item);
        if (row > 0) {
            QTreeWidgetItem* above = parent ? parent->child(row - 1) : m_table->topLevelItem(row - 1);
            emit changeRequested(item->data(Number, IdRole).toString(),
                QJsonObject{{"parent", above->data(Number, IdRole).toString()}});
        }
    });
    bar->addSeparator();
    m_assign = command(tr("Assign"), "constructionAssign", tr("The selected elements belong to this task"));
    connect(m_assign, &QAction::triggered, this, [this] { emit assignRequested(selectedTasks().value(0)); });
    m_unassign = command(tr("Unassign"), "constructionUnassign", tr("The selected elements leave this task"));
    connect(m_unassign, &QAction::triggered, this, [this] { emit unassignRequested(selectedTasks().value(0)); });
    m_select = command(tr("Select"), "constructionSelect", tr("Select its elements"));
    connect(m_select, &QAction::triggered, this, [this] {
        QStringList guids;
        for (const QString& id : selectedTasks())
            for (const auto& g : m_byId.value(id).value("elements").toArray())
                guids << g.toString();
        emit selectElementsRequested(guids);
    });
    QAction* unscheduled = command(tr("Unscheduled"), "constructionUnscheduled", tr("Select the elements without a task"));
    connect(unscheduled, &QAction::triggered, this, &ConstructionPanel::selectUnscheduledRequested);
    bar->addSeparator();
    connect(command(tr("From model..."), "constructionGenerate"), &QAction::triggered, this, &ConstructionPanel::generateRequested);
    connect(command(tr("Import..."), "constructionImport"), &QAction::triggered, this, &ConstructionPanel::importRequested);
    connect(command(tr("Working days..."), "constructionCalendar"), &QAction::triggered, this, &ConstructionPanel::calendarRequested);
    layout->addWidget(bar);

    auto* time = new QHBoxLayout;
    time->setContentsMargins(4, 2, 4, 2);
    const auto button = [this, time](const char* name, const char* icon, const QString& tip) {
        auto* b = new QToolButton(this);
        b->setObjectName(QLatin1String(name));
        b->setIcon(themedIcon(QLatin1String(icon)));
        b->setToolTip(tip);
        b->setAutoRaise(true);
        time->addWidget(b);
        return b;
    };
    m_play = button("constructionPlay", "media-play", tr("Play"));
    m_stop = button("constructionStop", "media-stop", tr("Stop"));
    m_slider = new QSlider(Qt::Horizontal, this);
    m_slider->setObjectName(QStringLiteral("constructionSlider"));
    time->addWidget(m_slider, 1);
    m_dateEdit = new QDateEdit(this);
    m_dateEdit->setObjectName(QStringLiteral("constructionDate"));
    m_dateEdit->setCalendarPopup(true);
    m_dateEdit->setKeyboardTracking(false);
    time->addWidget(m_dateEdit);
    m_speed = new QSpinBox(this);
    m_speed->setObjectName(QStringLiteral("constructionSpeed"));
    m_speed->setRange(1, 1000);
    m_speed->setValue(7);
    m_speed->setSuffix(tr(" days/s"));
    time->addWidget(m_speed);
    m_video = new QToolButton(this);
    m_video->setObjectName(QStringLiteral("constructionVideo"));
    m_video->setText(tr("Video..."));
    m_video->setAutoRaise(true);
    time->addWidget(m_video);
    layout->addLayout(time);
    connect(m_play, &QToolButton::clicked, this, [this] { emit playRequested(!m_playing); });
    connect(m_stop, &QToolButton::clicked, this, &ConstructionPanel::stopRequested);
    connect(m_video, &QToolButton::clicked, this, &ConstructionPanel::videoRequested);
    connect(m_slider, &QSlider::valueChanged, this, [this](int day) {
        if (!m_filling)
            emit dateRequested(limit("start").addDays(day));
    });
    connect(m_dateEdit, &QDateEdit::dateChanged, this, [this](const QDate& d) {
        if (!m_filling)
            emit dateRequested(d);
    });

    auto* split = new QSplitter(Qt::Horizontal, this);
    split->setChildrenCollapsible(false);
    m_table = new QTreeWidget(split);
    m_table->setObjectName(QStringLiteral("constructionTasks"));
    m_table->setHeaderLabels({tr("No."), tr("Task"), tr("Kind"), tr("Days"), tr("Start"), tr("End"), tr("After"), tr("Elements")});
    m_table->headerItem()->setToolTip(After, tr("The tasks it waits for: 3, 5SS+2 (FS, SS, FF, SF and days)"));
    m_table->setUniformRowHeights(true);
    m_table->setSelectionMode(QAbstractItemView::ExtendedSelection);
    m_table->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOn); // the chart has one too: their rows stay level
    m_table->setEditTriggers(QAbstractItemView::DoubleClicked | QAbstractItemView::EditKeyPressed);
    m_table->setItemDelegate(new TaskDelegate(m_table));
    m_table->header()->setStretchLastSection(false);
    m_table->header()->setSectionsMovable(false);
    m_table->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    m_chart = new GanttChart(m_table, split);
    m_chart->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOn);
    split->addWidget(m_table);
    split->addWidget(m_chart);
    split->setStretchFactor(0, 1);
    split->setStretchFactor(1, 1);
    const QFontMetrics fm(font());
    const int digit = fm.horizontalAdvance(QLatin1Char('0'));
    const int widths[] = {digit * 9, digit * 24, digit * 11, digit * 6, digit * 12, digit * 12, digit * 10, digit * 10};
    for (int c = 0; c < ColumnCount; ++c)
        m_table->setColumnWidth(c, widths[c]);
    m_table->header()->moveSection(Kind, After); // the dates are what is read beside the bars
    split->setSizes({1000, 1000});
    layout->addWidget(split, 1);

    connect(m_table, &QTreeWidget::itemSelectionChanged, this, &ConstructionPanel::updateActions);
    connect(m_table, &QTreeWidget::itemChanged, this, [this](QTreeWidgetItem* item, int column) {
        if (m_filling)
            return;
        const QString id = item->data(Number, IdRole).toString();
        const QVariant v = item->data(column, Qt::EditRole);
        QJsonObject fields;
        switch (column) {
        case Number: fields["code"] = v.toString(); break;
        case Name: fields["name"] = v.toString(); break;
        case Kind: fields["kind"] = item->data(Kind, KindRole).toString(); break;
        case Days: fields["days"] = v.toInt(); break;
        case Start: fields["start"] = v.toDate().toString(Qt::ISODate); break;
        case Finish: fields["finish"] = v.toDate().toString(Qt::ISODate); break;
        case After: fields["predecessors"] = v.toString(); break;
        default: return;
        }
        // after the editor has closed: the answer fills the table again
        QTimer::singleShot(0, this, [this, id, fields] { emit changeRequested(id, fields); });
    });
    connect(m_chart, &GanttChart::taskMoved, this, [this](const QString& id, const QDate& start) {
        emit changeRequested(id, QJsonObject{{"start", start.toString(Qt::ISODate)}});
    });
    connect(m_chart, &GanttChart::taskResized, this, [this](const QString& id, const QDate& finish) {
        emit changeRequested(id, QJsonObject{{"finish", finish.toString(Qt::ISODate)}});
    });
    connect(m_chart, &GanttChart::dateClicked, this, &ConstructionPanel::dateRequested);
    setSchedule({});
}

QDate ConstructionPanel::limit(const char* key) const
{
    return isoDate(m_schedule.value(QLatin1String(key)));
}

void ConstructionPanel::setSchedule(const QJsonObject& schedule)
{
    const QStringList chosen = selectedTasks();
    const QString current = m_table->currentItem() ? m_table->currentItem()->data(Number, IdRole).toString() : QString();
    QSet<QString> closed;
    for (QTreeWidgetItemIterator it(m_table); *it; ++it)
        if ((*it)->childCount() && !(*it)->isExpanded())
            closed.insert((*it)->data(Number, IdRole).toString());
    const int scroll = m_table->verticalScrollBar()->value();

    m_filling = true;
    m_schedule = schedule;
    m_byId.clear();
    m_table->clear();
    QHash<QString, QTreeWidgetItem*> items;
    for (const auto& v : tasks()) { // a group comes before its tasks
        const QJsonObject t = v.toObject();
        const QString id = t.value("id").toString();
        m_byId.insert(id, t);
        auto* item = new QTreeWidgetItem;
        if (QTreeWidgetItem* parent = items.value(t.value("parent").toString()))
            parent->addChild(item);
        else
            m_table->addTopLevelItem(item);
        items.insert(id, item);
        const bool summary = t.value("summary").toBool();
        item->setFlags(Qt::ItemIsEnabled | Qt::ItemIsSelectable | Qt::ItemIsEditable);
        item->setData(Number, IdRole, id);
        item->setData(Number, SummaryRole, summary);
        item->setText(Number, t.value("code").toString());
        item->setText(Name, t.value("name").toString());
        item->setToolTip(Name, t.value("name").toString());
        if (!summary) {
            item->setText(Kind, kindText(t.value("kind").toString()));
            item->setData(Kind, KindRole, t.value("kind").toString());
            item->setText(After, t.value("links").toString());
            item->setToolTip(After, t.value("links").toString());
            item->setData(Elements, Qt::DisplayRole, int(t.value("elements").toArray().size()));
        }
        item->setData(Days, Qt::DisplayRole, t.value("days").toInt());
        item->setData(Start, Qt::DisplayRole, isoDate(t.value("start")));
        item->setData(Finish, Qt::DisplayRole, isoDate(t.value("finish")));
        for (const int c : {int(Days), int(Elements)})
            item->setTextAlignment(c, Qt::AlignRight | Qt::AlignVCenter);
        if (!t.value("not_before").toString().isEmpty())
            item->setToolTip(Start, tr("Not before %1").arg(QLocale().toString(isoDate(t.value("not_before")), QLocale::ShortFormat)));
        if (summary) {
            QFont bold = item->font(Name);
            bold.setBold(true);
            for (int c = 0; c < ColumnCount; ++c)
                item->setFont(c, bold);
        }
    }
    for (auto it = items.cbegin(); it != items.cend(); ++it)
        it.value()->setExpanded(!closed.contains(it.key()));
    if (QTreeWidgetItem* item = items.value(current))
        m_table->setCurrentItem(item, 0, QItemSelectionModel::NoUpdate);
    for (const QString& id : chosen)
        if (QTreeWidgetItem* item = items.value(id))
            item->setSelected(true);
    m_table->verticalScrollBar()->setValue(scroll);

    const bool any = !m_byId.isEmpty();
    if (any) { // one day after the end the building is finished
        const QDate first = limit("start"), last = limit("finish").addDays(1);
        m_slider->setRange(0, int(first.daysTo(last)));
        m_dateEdit->setDateRange(first, last);
        if (!m_chart->date().isValid())
            m_dateEdit->setDate(first);
    }
    for (QWidget* w : {static_cast<QWidget*>(m_play), static_cast<QWidget*>(m_slider), static_cast<QWidget*>(m_dateEdit),
                       static_cast<QWidget*>(m_speed), static_cast<QWidget*>(m_video)})
        w->setEnabled(any);
    m_filling = false;
    m_chart->setTasks(tasks(), m_schedule.value("workdays").toArray(), m_schedule.value("holidays").toArray());
    updateActions();
}

QStringList ConstructionPanel::selectedTasks() const
{
    QStringList out;
    for (QTreeWidgetItemIterator it(m_table, QTreeWidgetItemIterator::Selected); *it; ++it)
        out << (*it)->data(Number, IdRole).toString();
    return out;
}

void ConstructionPanel::selectTask(const QString& id)
{
    for (QTreeWidgetItemIterator it(m_table); *it; ++it)
        if ((*it)->data(Number, IdRole).toString() == id) {
            m_table->setCurrentItem(*it);
            m_table->scrollToItem(*it);
        }
}

void ConstructionPanel::updateActions()
{
    const QStringList chosen = selectedTasks();
    const QJsonObject one = chosen.size() == 1 ? m_byId.value(chosen.first()) : QJsonObject();
    const bool leaf = !one.isEmpty() && !one.value("summary").toBool();
    m_delete->setEnabled(!chosen.isEmpty());
    m_assign->setEnabled(leaf);
    m_unassign->setEnabled(leaf && !one.value("elements").toArray().isEmpty());
    m_select->setEnabled(std::any_of(chosen.begin(), chosen.end(),
        [this](const QString& id) { return !m_byId.value(id).value("elements").toArray().isEmpty(); }));
    m_outdent->setEnabled(!one.value("parent").toString().isEmpty());
    QTreeWidgetItem* item = one.isEmpty() ? nullptr : m_table->selectedItems().value(0);
    m_indent->setEnabled(item && (item->parent() ? item->parent()->indexOfChild(item) : m_table->indexOfTopLevelItem(item)) > 0);
}

void ConstructionPanel::setDate(const QDate& date)
{
    m_filling = true;
    const QDate first = limit("start");
    if (first.isValid()) {
        m_slider->setValue(date.isValid() ? int(first.daysTo(date)) : 0);
        m_dateEdit->setDate(date.isValid() ? date : first);
    }
    m_stop->setEnabled(date.isValid());
    m_filling = false;
    m_chart->setDate(date);
}

void ConstructionPanel::setPlaying(bool playing)
{
    m_playing = playing;
    m_play->setIcon(themedIcon(playing ? QStringLiteral("media-pause") : QStringLiteral("media-play")));
    m_play->setToolTip(playing ? tr("Pause") : tr("Play"));
}

double ConstructionPanel::daysPerSecond() const
{
    return m_speed->value();
}

QStringList ConstructionPanel::workOn(const QDate& date) const
{
    QStringList out;
    for (const auto& v : tasks()) {
        const QJsonObject t = v.toObject();
        if (!t.value("summary").toBool() && isoDate(t.value("start")) <= date && date <= isoDate(t.value("finish")))
            out << t.value("name").toString();
    }
    return out;
}

void ConstructionPanel::showEvent(QShowEvent* event)
{
    QWidget::showEvent(event);
    emit shown();
}

void ConstructionPanel::hideEvent(QHideEvent* event)
{
    QWidget::hideEvent(event);
    if (!event->spontaneous()) // a minimised window goes on
        emit hidden();
}

} // namespace kimbim
