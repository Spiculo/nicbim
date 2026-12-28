// SPDX-License-Identifier: GPL-3.0-or-later
#include "CostPanel.h"

#include <QAction>
#include <QComboBox>
#include <QDate>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QHelpEvent>
#include <QLabel>
#include <QLineEdit>
#include <QLocale>
#include <QPainter>
#include <QPainterPath>
#include <QRegularExpressionValidator>
#include <QScrollBar>
#include <QSplitter>
#include <QStyledItemDelegate>
#include <QTableWidget>
#include <QTimer>
#include <QToolBar>
#include <QToolTip>
#include <QVBoxLayout>

#include <algorithm>
#include <cmath>

namespace kimbim {

namespace {

enum Column { Type, Quantity, Unit, Labour, Material, Equipment, Other, Price, Cost, ColumnCount };

struct Part {
    const char* key;
    QColor colour;
};

const QVector<Part>& parts()
{
    static const QVector<Part> all{{"labour", QColor(0x46, 0x82, 0xd2)}, {"material", QColor(0xeb, 0xa0, 0x1e)},
        {"equipment", QColor(0x8c, 0x64, 0xb4)}, {"other", QColor(0x82, 0x8c, 0x96)}};
    return all;
}

QString partName(const QString& key)
{
    if (key == QLatin1String("labour"))
        return CostPanel::tr("Labour");
    if (key == QLatin1String("material"))
        return CostPanel::tr("Material");
    if (key == QLatin1String("equipment"))
        return CostPanel::tr("Equipment");
    return CostPanel::tr("Other");
}

QString unitText(const QString& unit)
{
    if (unit == QLatin1String("m3"))
        return QStringLiteral("m³");
    if (unit == QLatin1String("m2"))
        return QStringLiteral("m²");
    if (unit == QLatin1String("m"))
        return QStringLiteral("m");
    return CostPanel::tr("pcs");
}

// A list for the unit, a number for a price. Leaving an editor without a change is not an edit.
class PriceDelegate : public QStyledItemDelegate {
public:
    using QStyledItemDelegate::QStyledItemDelegate;

    QWidget* createEditor(QWidget* parent, const QStyleOptionViewItem&, const QModelIndex& index) const override
    {
        if (index.column() == Unit) {
            auto* box = new QComboBox(parent);
            for (const char* u : {"m3", "m2", "m", "pcs"})
                box->addItem(unitText(QLatin1String(u)), QLatin1String(u));
            return box;
        }
        auto* edit = new QLineEdit(parent);
        auto* check = new QDoubleValidator(0, 1e12, 6, edit);
        check->setNotation(QDoubleValidator::StandardNotation);
        edit->setValidator(check);
        return edit;
    }

    void setEditorData(QWidget* editor, const QModelIndex& index) const override
    {
        if (auto* box = qobject_cast<QComboBox*>(editor)) {
            box->setCurrentIndex(box->findData(index.data(Qt::UserRole)));
        } else if (auto* edit = qobject_cast<QLineEdit*>(editor)) {
            const double v = index.data(Qt::UserRole).toDouble();
            QLocale plain;
            plain.setNumberOptions(QLocale::OmitGroupSeparator);
            edit->setText(v == 0 ? QString() : plain.toString(v, 'g', 12));
        }
    }

    void setModelData(QWidget* editor, QAbstractItemModel* model, const QModelIndex& index) const override
    {
        QVariant now;
        if (auto* box = qobject_cast<QComboBox*>(editor)) {
            now = box->currentData();
        } else if (auto* edit = qobject_cast<QLineEdit*>(editor)) {
            bool ok = edit->text().trimmed().isEmpty();
            const double v = ok ? 0.0 : QLocale().toDouble(edit->text(), &ok);
            if (!ok)
                return;
            now = v;
        }
        if (now != index.data(Qt::UserRole))
            model->setData(index, now, Qt::UserRole);
    }
};

} // namespace

// ---------------------------------------------------------------- the chart

CostChart::CostChart(QWidget* parent)
    : QWidget(parent)
{
    setObjectName(QStringLiteral("costChart"));
    setMouseTracking(true);
}

void CostChart::setData(const QJsonObject& data)
{
    m_periods = data.value("periods").toArray();
    m_period = data.value("period").toString();
    m_currency = data.value("currency").toString();
    m_unscheduled = data.value("unscheduled").toDouble();
    update();
}

QRectF CostChart::plot() const
{
    const QFontMetrics fm(font());
    return QRectF(rect()).adjusted(8, fm.height() * 1.8, -8, -fm.height() * 1.4);
}

QString CostChart::periodName(const QJsonObject& p) const
{
    const QDate start = QDate::fromString(p.value("start").toString(), Qt::ISODate);
    return m_period == QLatin1String("month") ? QLocale().toString(start, QStringLiteral("MMM yyyy"))
                                              : QLocale().toString(start, QLocale::ShortFormat);
}

void CostChart::paintEvent(QPaintEvent*)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    p.fillRect(rect(), palette().base());
    const QFontMetrics fm(font());
    const QColor ink = palette().color(QPalette::Text);
    if (m_periods.isEmpty()) {
        p.setPen(palette().color(QPalette::PlaceholderText));
        p.drawText(rect().adjusted(8, 8, -8, -8), Qt::AlignCenter | Qt::TextWordWrap,
            tr("No construction task has elements with a price"));
        return;
    }
    const QRectF area = plot();
    double most = 0, all = 0;
    for (const auto& v : std::as_const(m_periods)) {
        most = std::max(most, v.toObject().value("cost").toDouble());
        all = std::max(all, v.toObject().value("cumulative").toDouble());
    }
    if (most <= 0 || all <= 0)
        return;
    int x = 8; // what the colours are
    QStringList used;
    for (const Part& part : parts())
        for (const auto& v : std::as_const(m_periods))
            if (v.toObject().value("costs").toObject().value(QLatin1String(part.key)).toDouble() > 0) {
                used << QLatin1String(part.key);
                break;
            }
    for (const Part& part : parts()) {
        if (!used.contains(QLatin1String(part.key)))
            continue;
        const QString name = partName(QLatin1String(part.key));
        p.fillRect(QRectF(x, fm.height() * 0.45, 9, 9), part.colour);
        p.setPen(ink);
        p.drawText(x + 13, fm.ascent() + 4, name);
        x += 13 + fm.horizontalAdvance(name) + 12;
    }
    if (m_unscheduled > 0) {
        const QString text = tr("Not in the schedule: %1").arg(CostPanel::money(m_unscheduled, m_currency));
        if (width() - 8 - fm.horizontalAdvance(text) > x)
            p.drawText(width() - 8 - fm.horizontalAdvance(text), fm.ascent() + 4, text);
    }
    const double step = area.width() / double(m_periods.size());
    const double bar = std::max(1.0, step * 0.7);
    QPainterPath line;
    double free = -1;
    for (int i = 0; i < m_periods.size(); ++i) {
        const QJsonObject o = m_periods.at(i).toObject();
        const double left = area.left() + i * step + (step - bar) / 2;
        double y = area.bottom();
        for (const Part& part : parts()) {
            const double h = o.value("costs").toObject().value(QLatin1String(part.key)).toDouble() / most * area.height();
            p.fillRect(QRectF(left, y - h, bar, h), part.colour);
            y -= h;
        }
        const QPointF point(area.left() + (i + 1) * step, area.bottom() - o.value("cumulative").toDouble() / all * area.height());
        if (i == 0)
            line.moveTo(area.left(), area.bottom());
        line.lineTo(point);
        const QString name = periodName(o);
        const double centre = left + bar / 2, w = fm.horizontalAdvance(name);
        if (centre - w / 2 > free && centre + w / 2 <= width()) {
            p.setPen(ink);
            p.drawText(QPointF(centre - w / 2, height() - fm.descent() - 2), name);
            free = centre + w / 2 + 8;
        }
    }
    p.setPen(palette().color(QPalette::Mid));
    p.drawLine(area.bottomLeft(), area.bottomRight());
    p.setPen(QPen(ink, 1.8));
    p.setBrush(Qt::NoBrush);
    p.drawPath(line);
}

bool CostChart::event(QEvent* event)
{
    if (event->type() == QEvent::ToolTip && !m_periods.isEmpty()) {
        const auto* help = static_cast<QHelpEvent*>(event);
        const QRectF area = plot();
        const int i = int(std::floor((help->pos().x() - area.left()) / (area.width() / double(m_periods.size()))));
        if (i >= 0 && i < m_periods.size()) {
            const QJsonObject o = m_periods.at(i).toObject();
            QStringList lines{periodName(o)};
            for (const Part& part : parts())
                if (const double v = o.value("costs").toObject().value(QLatin1String(part.key)).toDouble(); v > 0)
                    lines << QStringLiteral("%1: %2").arg(partName(QLatin1String(part.key)), CostPanel::money(v, m_currency));
            lines << tr("Cost: %1").arg(CostPanel::money(o.value("cost").toDouble(), m_currency))
                  << tr("Up to here: %1").arg(CostPanel::money(o.value("cumulative").toDouble(), m_currency));
            QToolTip::showText(help->globalPos(), lines.join(QLatin1Char('\n')), this);
        } else {
            QToolTip::hideText();
        }
        return true;
    }
    return QWidget::event(event);
}

// ---------------------------------------------------------------- the panel

QString CostPanel::money(double value, const QString& currency)
{
    const QString number = QLocale().toString(value, 'f', 2);
    return currency.isEmpty() ? number : currency + QChar(0xa0) + number;
}

CostPanel::CostPanel(QWidget* parent)
    : QWidget(parent)
{
    setObjectName(QStringLiteral("costPanel"));
    auto* layout = new QVBoxLayout(this);
    layout->setContentsMargins(0, 0, 0, 0);
    layout->setSpacing(0);

    auto* bar = new QToolBar(this);
    bar->setToolButtonStyle(Qt::ToolButtonTextOnly);
    const auto command = [bar](const QString& text, const char* name, const QString& tip = QString()) {
        QAction* a = bar->addAction(text);
        a->setObjectName(QLatin1String(name));
        if (!tip.isEmpty())
            a->setToolTip(tip);
        return a;
    };
    m_select = command(tr("Select"), "costSelect", tr("Select the elements of these types"));
    connect(m_select, &QAction::triggered, this, [this] { emit selectRequested(guidsOf("elements")); });
    m_selectUnmeasured = command(tr("Not measured"), "costUnmeasured",
        tr("Select the elements that have no quantity in the unit of their price"));
    connect(m_selectUnmeasured, &QAction::triggered, this, [this] { emit selectRequested(guidsOf("unmeasured")); });
    bar->addSeparator();
    m_export = command(tr("Export IFC..."), "costExport", tr("A copy of the model with the bill in it"));
    connect(m_export, &QAction::triggered, this, &CostPanel::exportRequested);
    m_refresh = command(tr("Refresh"), "costRefresh");
    m_refresh->setVisible(false);
    connect(m_refresh, &QAction::triggered, this, &CostPanel::refreshRequested);
    bar->addSeparator();
    bar->addWidget(new QLabel(tr("Currency:") + QLatin1Char(' '), bar));
    m_currency = new QLineEdit(bar);
    m_currency->setObjectName(QStringLiteral("costCurrency"));
    m_currency->setMaxLength(3);
    m_currency->setPlaceholderText(QStringLiteral("—"));
    m_currency->setToolTip(tr("Three letters: UYU, USD, EUR..."));
    m_currency->setValidator(new QRegularExpressionValidator(QRegularExpression(QStringLiteral("([A-Za-z]{3})?")), m_currency));
    m_currency->setFixedWidth(fontMetrics().horizontalAdvance(QStringLiteral("WWWW")) + 12);
    connect(m_currency, &QLineEdit::editingFinished, this, [this] {
        const QString code = m_currency->text().toUpper();
        if (!m_filling && code != m_estimate.value("currency").toString())
            emit currencyChanged(code);
    });
    bar->addWidget(m_currency);
    m_period = new QComboBox(bar);
    m_period->setObjectName(QStringLiteral("costPeriod"));
    m_period->addItem(tr("Months"), QStringLiteral("month"));
    m_period->addItem(tr("Weeks"), QStringLiteral("week"));
    m_period->addItem(tr("Days"), QStringLiteral("day"));
    connect(m_period, &QComboBox::currentIndexChanged, this, &CostPanel::periodChanged);
    auto* gap = new QWidget(bar);
    gap->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
    bar->addWidget(gap);
    bar->addWidget(m_period);
    layout->addWidget(bar);

    auto* split = new QSplitter(Qt::Horizontal, this);
    split->setChildrenCollapsible(false);
    m_table = new QTableWidget(0, ColumnCount, split);
    m_table->setObjectName(QStringLiteral("costTable"));
    m_table->setHorizontalHeaderLabels({tr("Type"), tr("Quantity"), tr("Unit"), tr("Labour"), tr("Material"),
        tr("Equipment"), tr("Other"), tr("Unit price"), tr("Cost")});
    m_table->verticalHeader()->hide();
    m_table->verticalHeader()->setDefaultSectionSize(fontMetrics().height() + 6);
    m_table->setShowGrid(false);
    m_table->setAlternatingRowColors(true);
    m_table->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_table->setEditTriggers(QAbstractItemView::DoubleClicked | QAbstractItemView::EditKeyPressed | QAbstractItemView::AnyKeyPressed);
    m_table->setItemDelegate(new PriceDelegate(m_table));
    m_chart = new CostChart(split);
    split->addWidget(m_table);
    split->addWidget(m_chart);
    split->setStretchFactor(0, 7);
    split->setStretchFactor(1, 3);
    split->setSizes({7000, 3000});
    const int digit = fontMetrics().horizontalAdvance(QLatin1Char('0'));
    const int widths[] = {digit * 18, digit * 9, digit * 6, digit * 8, digit * 9, digit * 11, digit * 8, digit * 10, digit * 11};
    for (int c = 0; c < ColumnCount; ++c)
        m_table->setColumnWidth(c, widths[c]);
    layout->addWidget(split, 1);

    auto* foot = new QHBoxLayout;
    foot->setContentsMargins(6, 3, 6, 3);
    foot->setSpacing(16);
    m_total = new QLabel(this);
    m_total->setObjectName(QStringLiteral("costTotal"));
    QFont bold = m_total->font();
    bold.setBold(true);
    m_total->setFont(bold);
    m_missing = new QLabel(this);
    m_missing->setObjectName(QStringLiteral("costMissing"));
    foot->addWidget(m_total);
    foot->addWidget(m_missing, 1);
    layout->addLayout(foot);

    connect(m_table, &QTableWidget::itemSelectionChanged, this, &CostPanel::updateActions);
    connect(m_table, &QTableWidget::itemChanged, this, [this](QTableWidgetItem* item) {
        if (m_filling)
            return;
        static const QHash<int, QString> keys{{Unit, "unit"}, {Labour, "labour"}, {Material, "material"},
            {Equipment, "equipment"}, {Other, "other"}};
        const QString key = keys.value(item->column());
        if (key.isEmpty())
            return;
        QJsonObject row{{"type", m_table->item(item->row(), Type)->text()},
            {"unit", m_table->item(item->row(), Unit)->data(Qt::UserRole).toString()}};
        row[key] = QJsonValue::fromVariant(item->data(Qt::UserRole));
        // after the editor has closed: the answer fills the table again
        QTimer::singleShot(0, this, [this, row] { emit priceChanged(row); });
    });
    setEstimate({});
}

void CostPanel::setEstimate(const QJsonObject& estimate)
{
    QSet<QString> chosen;
    for (const QModelIndex& i : m_table->selectionModel()->selectedRows())
        chosen.insert(m_table->item(i.row(), Type)->text());
    const QTableWidgetItem* at = m_table->currentItem();
    const QString current = at ? m_table->item(at->row(), Type)->text() : QString();
    const int column = at ? at->column() : 0, scroll = m_table->verticalScrollBar()->value();

    m_filling = true;
    m_estimate = estimate;
    const QString currency = estimate.value("currency").toString();
    const QJsonArray rows = estimate.value("rows").toArray();
    m_table->clearSelection();
    m_table->setRowCount(int(rows.size()));
    const QLocale locale;
    const QColor pale = palette().color(QPalette::PlaceholderText);
    for (int i = 0; i < rows.size(); ++i) {
        const QJsonObject r = rows.at(i).toObject();
        const auto put = [&](int c, const QString& text, const QVariant& value = {}, bool editable = false) {
            auto* item = new QTableWidgetItem(text);
            item->setFlags(Qt::ItemIsEnabled | Qt::ItemIsSelectable | (editable ? Qt::ItemIsEditable : Qt::NoItemFlags));
            if (value.isValid())
                item->setData(Qt::UserRole, value);
            if (c != Type && c != Unit)
                item->setTextAlignment(Qt::AlignRight | Qt::AlignVCenter);
            m_table->setItem(i, c, item);
            return item;
        };
        put(Type, r.value("type").toString())->setToolTip(r.value("type").toString() + QLatin1Char('\n') + r.value("class").toString());
        const QString unit = r.value("unit").toString();
        const int elements = int(r.value("elements").toArray().size()), missing = int(r.value("unmeasured").toArray().size());
        auto* quantity = put(Quantity, missing == elements && elements ? QStringLiteral("—")
                                                                       : locale.toString(r.value("quantity").toDouble(), 'f', unit == QLatin1String("pcs") ? 0 : 2));
        if (missing) {
            quantity->setText(quantity->text() + QStringLiteral(" ⚠"));
            quantity->setToolTip(tr("%n element(s) not measured in %1", nullptr, missing).arg(unitText(unit)));
        }
        put(Unit, unitText(unit), unit, true);
        int c = Labour;
        for (const Part& part : parts()) {
            const double v = r.value(QLatin1String(part.key)).toDouble();
            put(c++, v == 0 ? QString() : locale.toString(v, 'f', 2), v, true);
        }
        const bool priced = r.value("rate").toDouble() > 0;
        put(Price, priced ? locale.toString(r.value("rate").toDouble(), 'f', 2) : QStringLiteral("—"));
        auto* cost = put(Cost, priced ? locale.toString(r.value("cost").toDouble(), 'f', 2) : QStringLiteral("—"));
        if (!priced)
            for (QTableWidgetItem* item : {m_table->item(i, Price), cost})
                item->setForeground(pale);
        if (chosen.contains(r.value("type").toString()))
            m_table->selectionModel()->select(m_table->model()->index(i, 0), QItemSelectionModel::Select | QItemSelectionModel::Rows);
        if (!current.isEmpty() && r.value("type").toString() == current)
            m_table->selectionModel()->setCurrentIndex(m_table->model()->index(i, column), QItemSelectionModel::NoUpdate);
    }
    m_table->verticalScrollBar()->setValue(scroll);
    if (!m_currency->hasFocus() || m_currency->text().compare(currency, Qt::CaseInsensitive) == 0)
        m_currency->setText(currency);
    m_total->setText(tr("Total: %1").arg(money(estimate.value("total").toDouble(), currency)));
    QStringList notes;
    if (const int n = int(estimate.value("unpriced").toArray().size()))
        notes << tr("%n type(s) without a price", nullptr, n);
    if (const int n = estimate.value("unmeasured").toInt())
        notes << tr("%n element(s) not measured", nullptr, n);
    m_missing->setText(notes.join(QStringLiteral(" · ")));
    m_filling = false;
    setStale(false);
    updateActions();
}

QString CostPanel::totalText() const
{
    return m_total->text();
}

QString CostPanel::period() const
{
    return m_period->currentData().toString();
}

void CostPanel::setStale(bool stale)
{
    m_refresh->setVisible(stale);
    m_table->setEnabled(!stale);
    m_chart->setEnabled(!stale);
}

QStringList CostPanel::guidsOf(const char* key) const
{
    QStringList out;
    const QJsonArray rows = m_estimate.value("rows").toArray();
    for (const QModelIndex& i : m_table->selectionModel()->selectedRows())
        for (const auto& g : rows.at(i.row()).toObject().value(QLatin1String(key)).toArray())
            out << g.toString();
    return out;
}

void CostPanel::updateActions()
{
    m_select->setEnabled(!guidsOf("elements").isEmpty());
    m_selectUnmeasured->setEnabled(!guidsOf("unmeasured").isEmpty());
    m_export->setEnabled(m_table->rowCount() > 0);
}

void CostPanel::showEvent(QShowEvent* event)
{
    QWidget::showEvent(event);
    emit shown();
}

} // namespace kimbim
