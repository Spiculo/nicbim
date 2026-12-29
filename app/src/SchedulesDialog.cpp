// SPDX-License-Identifier: GPL-3.0-or-later
#include "SchedulesDialog.h"

#include "PythonEngine.h"

#include <QCheckBox>
#include <QColorDialog>
#include <QComboBox>
#include <QDialogButtonBox>
#include <QDoubleSpinBox>
#include <QElapsedTimer>
#include <QEvent>
#include <QFileDialog>
#include <QFormLayout>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QInputDialog>
#include <QJsonDocument>
#include <QLabel>
#include <QLineEdit>
#include <QListWidget>
#include <QLocale>
#include <QMenu>
#include <QMessageBox>
#include <QPushButton>
#include <QTabWidget>
#include <QTableWidget>
#include <QTimer>
#include <QVBoxLayout>

#include <algorithm>
#include <cmath>

namespace kimbim {

namespace {

constexpr int GuidsRole = Qt::UserRole;
constexpr int FieldRole = Qt::UserRole + 1;
constexpr int ShownRole = Qt::UserRole + 2; // the scheme editor: a field's text as first shown
constexpr int KindRole = Qt::UserRole + 3;  // "data", "group_header", "group_footer" or "total"
constexpr double QuickRefresh = 0.3; // seconds: refresh after every edit only below this

QString compact(const QJsonValue& v)
{
    if (v.isObject())
        return QString::fromUtf8(QJsonDocument(v.toObject()).toJson(QJsonDocument::Compact));
    if (v.isArray())
        return QString::fromUtf8(QJsonDocument(v.toArray()).toJson(QJsonDocument::Compact));
    return QString::fromUtf8(QJsonDocument(QJsonArray{v}).toJson(QJsonDocument::Compact)).mid(1).chopped(1);
}

QString fieldKey(const QJsonObject& f)
{
    if (f.value("source").toString() == QLatin1String("property"))
        return QStringLiteral("property:%1:%2").arg(f.value("pset").toString(), f.value("name").toString());
    return QStringLiteral("%1:%2").arg(f.value("source").toString(), f.value("name").toString());
}

QString unitSuffix(const QString& kind, const QString& unit)
{
    if (kind == QLatin1String("length"))
        return QStringLiteral(" (%1)").arg(unit);
    if (kind == QLatin1String("area"))
        return QStringLiteral(" (%1²)").arg(unit);
    if (kind == QLatin1String("volume"))
        return QStringLiteral(" (%1³)").arg(unit);
    return {};
}

QString fieldLabel(const QJsonObject& field)
{
    const QString label = field.value("label").toString();
    if (!label.isEmpty())
        return SchedulesDialog::translatedLabel(label);
    if (field.value("source").toString() == QLatin1String("property"))
        return QStringLiteral("%1 · %2").arg(field.value("pset").toString(), field.value("name").toString());
    return field.value("name").toString();
}

QString conditionLabel(const QString& op)
{
    static const QHash<QString, QString> labels = {
        {QStringLiteral("eq"), QObject::tr("Equals")},
        {QStringLiteral("ne"), QObject::tr("Does not equal")},
        {QStringLiteral("contains"), QObject::tr("Contains")},
        {QStringLiteral("not_contains"), QObject::tr("Does not contain")},
        {QStringLiteral("starts_with"), QObject::tr("Starts with")},
        {QStringLiteral("ends_with"), QObject::tr("Ends with")},
        {QStringLiteral("gt"), QObject::tr("Greater than")},
        {QStringLiteral("gte"), QObject::tr("At least")},
        {QStringLiteral("lt"), QObject::tr("Less than")},
        {QStringLiteral("lte"), QObject::tr("At most")},
        {QStringLiteral("is_empty"), QObject::tr("Is empty")},
        {QStringLiteral("is_not_empty"), QObject::tr("Is not empty")},
        {QStringLiteral("is_true"), QObject::tr("Is true")},
        {QStringLiteral("is_false"), QObject::tr("Is false")},
    };
    return labels.value(op, op);
}

QStringList operatorsFor(const QString& kind)
{
    if (kind == QLatin1String("number"))
        return {QStringLiteral("eq"), QStringLiteral("ne"), QStringLiteral("gt"), QStringLiteral("gte"),
                QStringLiteral("lt"), QStringLiteral("lte"), QStringLiteral("is_empty"),
                QStringLiteral("is_not_empty")};
    if (kind == QLatin1String("bool"))
        return {QStringLiteral("eq"), QStringLiteral("ne"), QStringLiteral("is_true"),
                QStringLiteral("is_false"), QStringLiteral("is_empty"), QStringLiteral("is_not_empty")};
    if (kind == QLatin1String("text"))
        return {QStringLiteral("eq"), QStringLiteral("ne"), QStringLiteral("contains"),
                QStringLiteral("not_contains"), QStringLiteral("starts_with"), QStringLiteral("ends_with"),
                QStringLiteral("is_empty"), QStringLiteral("is_not_empty")};
    return {QStringLiteral("eq"), QStringLiteral("ne"), QStringLiteral("contains"),
            QStringLiteral("not_contains"), QStringLiteral("starts_with"), QStringLiteral("ends_with"),
            QStringLiteral("gt"), QStringLiteral("gte"), QStringLiteral("lt"), QStringLiteral("lte"),
            QStringLiteral("is_true"), QStringLiteral("is_false"), QStringLiteral("is_empty"),
            QStringLiteral("is_not_empty")};
}

bool takesNoValue(const QString& op)
{
    return op == QLatin1String("is_empty") || op == QLatin1String("is_not_empty") ||
           op == QLatin1String("is_true") || op == QLatin1String("is_false");
}

QString valueText(const QJsonValue& value)
{
    if (value.isBool())
        return value.toBool() ? QStringLiteral("true") : QStringLiteral("false");
    if (value.isDouble())
        return QString::number(value.toDouble());
    if (value.isString())
        return value.toString();
    return {};
}

QString styleText(const QJsonObject& style)
{
    QStringList parts;
    if (!style.value("fill").toString().isEmpty())
        parts << QStringLiteral("fill %1").arg(style.value("fill").toString());
    if (!style.value("text").toString().isEmpty())
        parts << QStringLiteral("text %1").arg(style.value("text").toString());
    if (style.value("bold").toBool())
        parts << QObject::tr("Bold");
    return parts.join(QStringLiteral(", "));
}

QJsonObject plainField(const QJsonObject& field)
{
    QJsonObject out;
    out["source"] = field.value("source");
    out["name"] = field.value("name");
    if (field.contains("pset"))
        out["pset"] = field.value("pset");
    return out;
}

void selectField(QComboBox* combo, const QJsonObject& field)
{
    const QString key = fieldKey(field);
    for (int i = 0; i < combo->count(); ++i) {
        if (fieldKey(combo->itemData(i).toJsonObject()) == key) {
            combo->setCurrentIndex(i);
            return;
        }
    }
    combo->addItem(fieldLabel(field), field);
    combo->setCurrentIndex(combo->count() - 1);
}

} // namespace

QString SchedulesDialog::translatedLabel(const QString& english)
{
    static const QHash<QString, QString> labels = {
        {QStringLiteral("Name"), tr("Name")}, {QStringLiteral("Mark"), tr("Mark")},
        {QStringLiteral("Long name"), tr("Long name")}, {QStringLiteral("Description"), tr("Description")},
        {QStringLiteral("Object type"), tr("Object type")}, {QStringLiteral("Predefined type"), tr("Predefined type")},
        {QStringLiteral("Class"), tr("Class")}, {QStringLiteral("Type"), tr("Type")}, {QStringLiteral("Level"), tr("Level")},
        {QStringLiteral("Length"), tr("Length")}, {QStringLiteral("Height"), tr("Height")}, {QStringLiteral("Width"), tr("Width")},
        {QStringLiteral("Thickness"), tr("Thickness")}, {QStringLiteral("Perimeter"), tr("Perimeter")},
        {QStringLiteral("Area"), tr("Area")}, {QStringLiteral("Gross area"), tr("Gross area")},
        {QStringLiteral("Net area"), tr("Net area")}, {QStringLiteral("Section area"), tr("Section area")},
        {QStringLiteral("Kind"), tr("Kind")}, {QStringLiteral("Unit"), tr("Unit")},
        {QStringLiteral("Unit price"), tr("Unit price")}, {QStringLiteral("Cost"), tr("Cost")},
        {QStringLiteral("Gross side area"), tr("Gross side area")}, {QStringLiteral("Net side area"), tr("Net side area")},
        {QStringLiteral("Inside face length"), tr("Inside face length")},
        {QStringLiteral("Outside face length"), tr("Outside face length")},
        {QStringLiteral("Opening area"), tr("Opening area")}, {QStringLiteral("Volume"), tr("Volume")},
        {QStringLiteral("Gross volume"), tr("Gross volume")}, {QStringLiteral("Count"), tr("Count")},
        {QStringLiteral("Number"), tr("Number")},
        // D248: the MEP and structural schedules
        {QStringLiteral("Flow (L/s)"), tr("Flow (L/s)")}, {QStringLiteral("Velocity (m/s)"), tr("Velocity (m/s)")},
        {QStringLiteral("Pressure drop (Pa)"), tr("Pressure drop (Pa)")},
        {QStringLiteral("Nominal size"), tr("Nominal size")}, {QStringLiteral("Diameter"), tr("Diameter")},
        {QStringLiteral("Slope"), tr("Slope")}, {QStringLiteral("Loading units"), tr("Loading units")},
        {QStringLiteral("Discharge units"), tr("Discharge units")},
        {QStringLiteral("Design flow (L/s)"), tr("Design flow (L/s)")}, {QStringLiteral("Power (VA)"), tr("Power (VA)")},
        {QStringLiteral("Load class"), tr("Load class")}, {QStringLiteral("Utilisation"), tr("Utilisation")},
        {QStringLiteral("Status"), tr("Status")}, {QStringLiteral("Governing"), tr("Governing")},
        {QStringLiteral("Deflection"), tr("Deflection")}, {QStringLiteral("Deflection limit"), tr("Deflection limit")},
    };
    return labels.value(english, english);
}

QString SchedulesDialog::translatedSchemeName(const QString& english)
{
    static const QHash<QString, QString> names = {
        {QStringLiteral("Doors"), tr("Doors")}, {QStringLiteral("Windows"), tr("Windows")},
        {QStringLiteral("Walls"), tr("Walls")}, {QStringLiteral("Slabs"), tr("Slabs")},
        {QStringLiteral("Columns"), tr("Columns")}, {QStringLiteral("Beams"), tr("Beams")},
        {QStringLiteral("Rooms"), tr("Rooms")},
        {QStringLiteral("Building materials"), tr("Building materials")}, // D96: the material take-off
        {QStringLiteral("Building material"), tr("Building material")},
        {QStringLiteral("Ducts"), tr("Ducts")}, {QStringLiteral("Pipes"), tr("Pipes")}, // D248
        {QStringLiteral("Fixtures and terminals"), tr("Fixtures and terminals")},
        {QStringLiteral("Electrical devices"), tr("Electrical devices")},
        {QStringLiteral("Structural results"), tr("Structural results")},
    };
    return names.value(english, english);
}

SchedulesDialog::SchedulesDialog(QWidget* parent)
    : QDialog(parent)
    , m_scheme(new QComboBox(this))
    , m_merge(new QCheckBox(tr("&Merge identical items"), this))
    , m_table(new QTableWidget(this))
    , m_embedded(new QTableWidget(this))
    , m_embeddedLabel(new QLabel(tr("Embedded schedule"), this))
    , m_status(new QLabel(this))
    , m_delete(new QPushButton(tr("&Delete"), this))
{
    setObjectName(QStringLiteral("schedulesDialog"));
    setWindowTitle(tr("Schedules"));
    setWindowFlag(Qt::WindowMaximizeButtonHint);
    setModal(false);
    m_scheme->setObjectName(QStringLiteral("scheduleScheme"));
    m_merge->setObjectName(QStringLiteral("scheduleMerge"));
    m_merge->setToolTip(tr("One row per group of elements that share the scheme's group fields, with their quantities summed"));
    m_table->setObjectName(QStringLiteral("scheduleTable"));
    m_table->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_table->setSelectionMode(QAbstractItemView::ExtendedSelection);
    m_table->setEditTriggers(QAbstractItemView::DoubleClicked | QAbstractItemView::EditKeyPressed);
    m_table->horizontalHeader()->setStretchLastSection(true);
    m_table->verticalHeader()->setVisible(false);
    m_table->setToolTip(tr("Click rows to select their elements; double-click a name, mark or property to edit it"));
    m_embedded->setObjectName(QStringLiteral("scheduleEmbedded"));
    m_embedded->setEditTriggers(QAbstractItemView::NoEditTriggers);
    m_embedded->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_embedded->horizontalHeader()->setStretchLastSection(true);
    m_embedded->verticalHeader()->setVisible(false);
    m_embedded->hide();
    m_embeddedLabel->setObjectName(QStringLiteral("scheduleEmbeddedLabel"));
    m_embeddedLabel->hide();
    m_delete->setObjectName(QStringLiteral("scheduleDelete"));

    auto* create = new QPushButton(tr("&New..."), this);
    auto* edit = new QPushButton(tr("&Edit..."), this);
    auto* refreshButton = new QPushButton(tr("&Refresh"), this);
    auto* exportButton = new QPushButton(tr("E&xport..."), this);
    exportButton->setObjectName(QStringLiteral("scheduleExport"));
    auto* keySchedules = new QPushButton(tr("&Key schedules..."), this); // W5.8
    keySchedules->setObjectName(QStringLiteral("scheduleKeySchedules"));
    keySchedules->setToolTip(tr("Named keys that assign shared property values to many elements"));
    auto* top = new QHBoxLayout;
    top->addWidget(new QLabel(tr("Schedule:"), this));
    top->addWidget(m_scheme, 1);
    top->addWidget(m_merge);
    for (QPushButton* b : {create, edit, m_delete, refreshButton, exportButton, keySchedules})
        top->addWidget(b);
    auto* close = new QDialogButtonBox(QDialogButtonBox::Close, this);
    auto* bottom = new QHBoxLayout;
    bottom->addWidget(m_status, 1);
    bottom->addWidget(close);
    auto* layout = new QVBoxLayout(this);
    layout->addLayout(top);
    layout->addWidget(m_table, 1);
    layout->addWidget(m_embeddedLabel);
    layout->addWidget(m_embedded, 1);
    layout->addLayout(bottom);
    resize(900, 480);

    connect(close, &QDialogButtonBox::rejected, this, &QDialog::hide);
    connect(m_scheme, &QComboBox::currentIndexChanged, this, [this] {
        if (!m_filling)
            refresh();
    });
    connect(m_merge, &QCheckBox::toggled, this, [this] { refresh(); });
    connect(refreshButton, &QPushButton::clicked, this, [this] { refresh(); });
    connect(create, &QPushButton::clicked, this, [this] { editScheme(true); });
    connect(edit, &QPushButton::clicked, this, [this] { editScheme(false); });
    connect(m_delete, &QPushButton::clicked, this, &SchedulesDialog::deleteScheme);
    connect(exportButton, &QPushButton::clicked, this, &SchedulesDialog::exportSchedule);
    connect(keySchedules, &QPushButton::clicked, this, &SchedulesDialog::keySchedulesRequested);
    connect(m_table, &QTableWidget::itemChanged, this, &SchedulesDialog::onItemChanged);
    connect(m_table, &QTableWidget::itemSelectionChanged, this, [this] {
        if (m_filling)
            return;
        QStringList guids;
        QList<int> rows;
        for (const QModelIndex& i : m_table->selectionModel()->selectedRows())
            rows << i.row();
        std::sort(rows.begin(), rows.end());
        for (int r : std::as_const(rows))
            guids << guidsOfRow(r);
        refreshEmbedded(guids);
        if (!guids.isEmpty())
            emit selectRequested(guids);
    });
    reloadSchemes(QStringLiteral("doors"));
}

QJsonObject SchedulesDialog::bridge(const char* fn, const QStringList& args) const
{
    QString error;
    QJsonObject r = PythonEngine::instance().callJson(fn, args, &error).object();
    if (r.isEmpty() && !error.isEmpty())
        r = QJsonObject{{"ok", false}, {"error", error}};
    return r;
}

void SchedulesDialog::reloadSchemes(const QString& select)
{
    m_schemes = bridge("schedule_schemes").value("schemes").toArray();
    m_filling = true;
    m_scheme->clear();
    for (const QJsonValue& v : std::as_const(m_schemes)) {
        const QJsonObject s = v.toObject();
        const QString name = s.value("builtin").toBool() && !s.value("modified").toBool()
            ? translatedSchemeName(s.value("name").toString()) : s.value("name").toString();
        m_scheme->addItem(name, s.value("id").toString());
    }
    const int i = m_scheme->findData(select);
    m_scheme->setCurrentIndex(i >= 0 ? i : 0);
    m_filling = false;
}

QString SchedulesDialog::currentScheme() const
{
    return m_scheme->currentData().toString();
}

void SchedulesDialog::showScheme(const QString& id)
{
    reloadSchemes(id);
    refresh();
}

void SchedulesDialog::refresh()
{
    m_stale = false;
    if (currentScheme().isEmpty())
        return;
    const QJsonObject s = [this] {
        for (const QJsonValue& v : std::as_const(m_schemes))
            if (v.toObject().value("id").toString() == currentScheme())
                return v.toObject();
        return QJsonObject();
    }();
    m_delete->setText(s.value("builtin").toBool() ? tr("Re&set") : tr("&Delete"));
    m_delete->setEnabled(!s.value("builtin").toBool() || s.value("modified").toBool());
    fill(bridge("schedule", {currentScheme(), m_merge->isChecked() ? QStringLiteral("true") : QStringLiteral("false")}));
    refreshEmbedded({});
}

void SchedulesDialog::modelChanged()
{
    if (!isVisible())
        return;
    if (m_seconds < QuickRefresh)
        QTimer::singleShot(0, this, [this] { refresh(); });
    else {
        m_stale = true;
        m_status->setText(tr("The model changed: Refresh to update the schedule"));
    }
}

void SchedulesDialog::refreshEmbedded(const QStringList& guids)
{
    QString child;
    for (const QJsonValue& v : std::as_const(m_schemes)) {
        const QJsonObject scheme = v.toObject();
        if (scheme.value("id").toString() == currentScheme()) {
            child = scheme.value("embedded").toString();
            break;
        }
    }
    if (child.isEmpty() || guids.isEmpty()) {
        m_embedded->hide();
        m_embeddedLabel->hide();
        return;
    }
    QJsonArray selected;
    for (const QString& guid : guids)
        selected.append(guid);
    const QJsonObject data = bridge("embedded_schedule",
        {currentScheme(), child, QString::fromUtf8(QJsonDocument(selected).toJson(QJsonDocument::Compact)),
         m_merge->isChecked() ? QStringLiteral("true") : QStringLiteral("false")});
    if (!data.value("ok").toBool()) {
        m_embedded->hide();
        m_embeddedLabel->hide();
        return;
    }
    const QJsonArray columns = data.value("columns").toArray();
    QStringList headers;
    for (const QJsonValue& v : columns) {
        const QJsonObject column = v.toObject();
        headers << translatedLabel(column.value("label").toString());
    }
    const QJsonArray rows = data.value("rows").toArray();
    m_embedded->clear();
    m_embedded->setColumnCount(int(headers.size()));
    m_embedded->setHorizontalHeaderLabels(headers);
    m_embedded->setRowCount(int(rows.size()));
    for (int row = 0; row < rows.size(); ++row) {
        const QJsonArray values = rows[row].toObject().value("values").toArray();
        for (int column = 0; column < values.size(); ++column) {
            const QJsonValue value = values.at(column);
            const QString text = value.isNull() || value.isUndefined() ? QString()
                : value.isBool() ? (value.toBool() ? tr("Yes") : tr("No"))
                : value.isDouble() ? QString::number(value.toDouble(), 'g', 6)
                : value.toString();
            m_embedded->setItem(row, column, new QTableWidgetItem(text));
        }
    }
    m_embeddedLabel->show();
    m_embedded->show();
}

bool SchedulesDialog::event(QEvent* e)
{
    if (e->type() == QEvent::WindowActivate && m_stale)
        QTimer::singleShot(0, this, [this] { refresh(); });
    return QDialog::event(e);
}

QStringList SchedulesDialog::guidsOfRow(int row) const
{
    const QTableWidgetItem* item = m_table->item(row, 0);
    return item ? item->data(GuidsRole).toStringList() : QStringList();
}

void SchedulesDialog::fill(const QJsonObject& data)
{
    if (!data.value("ok").toBool()) {
        m_status->setText(tr("Could not make the schedule: %1").arg(data.value("error").toString()));
        return;
    }
    m_filling = true;
    const bool merged = data.value("merged").toBool();
    m_columns = data.value("columns").toArray();
    const QJsonArray rows = data.value("rows").toArray();
    const QJsonArray totals = data.value("totals").toArray();
    QStringList headers;
    QStringList kinds;
    const QString unit = data.value("unit").toString(QStringLiteral("m"));
    for (const QJsonValue& v : std::as_const(m_columns)) {
        const QJsonObject c = v.toObject();
        headers << translatedLabel(c.value("label").toString()) + unitSuffix(c.value("kind").toString(), unit);
        kinds << c.value("kind").toString();
    }
    if (merged) {
        headers << tr("Count");
        kinds << QStringLiteral("count");
    }
    m_table->clear();
    m_table->setColumnCount(int(headers.size()));
    m_table->setHorizontalHeaderLabels(headers);
    const int totalRow = int(rows.size());
    m_table->setRowCount(totalRow + 1);
    int dataRows = 0;
    for (const QJsonValue& v : rows)
        if (v.toObject().value("kind").toString(QStringLiteral("data")) == QLatin1String("data"))
            ++dataRows;
    m_rows = dataRows;
    const QLocale locale;
    auto text = [&](const QJsonValue& v, const QString& kind) -> QString {
        if (v.isNull() || v.isUndefined())
            return {};
        if (v.isBool())
            return v.toBool() ? tr("Yes") : tr("No");
        if (v.isDouble()) {
            if (kind == QLatin1String("count"))
                return locale.toString(qlonglong(std::llround(v.toDouble())));
            if (kind == QLatin1String("text"))
                return locale.toString(v.toDouble(), 'g', 12);
            return locale.toString(v.toDouble(), 'f', kind == QLatin1String("volume") ? 3 : 2);
        }
        return v.toString();
    };
    for (int r = 0; r < rows.size(); ++r) {
        const QJsonObject row = rows[r].toObject();
        const QJsonArray values = row.value("values").toArray();
        const QJsonArray varies = row.value("varies").toArray();
        const QJsonArray styles = row.value("styles").toArray();
        const QString rowKind = row.value("kind").toString(QStringLiteral("data"));
        const bool groupRow = rowKind != QLatin1String("data");
        QStringList guids;
        for (const QJsonValue& g : row.value("guids").toArray())
            guids << g.toString();
        for (int c = 0; c < m_columns.size(); ++c) {
            const QJsonObject col = m_columns[c].toObject();
            const QString kind = col.value("kind").toString();
            auto* item = new QTableWidgetItem(varies[c].toBool() ? tr("(varies)") : text(values[c], kind));
            if (kind != QLatin1String("text"))
                item->setTextAlignment(Qt::AlignRight | Qt::AlignVCenter);
            Qt::ItemFlags flags = Qt::ItemIsEnabled;
            if (!groupRow) {
                flags |= Qt::ItemIsSelectable;
                if (col.value("editable").toBool())
                    flags |= Qt::ItemIsEditable;
            }
            item->setFlags(flags);
            item->setData(FieldRole, col.value("field").toObject());
            if (c == 0) {
                item->setData(GuidsRole, guids);
                item->setData(KindRole, rowKind);
            }
            if (groupRow) {
                QFont font = item->font();
                font.setBold(true);
                item->setFont(font);
            }
            if (c < styles.size() && styles[c].isObject()) {
                const QJsonObject style = styles[c].toObject();
                const QColor fill(style.value("fill").toString());
                if (fill.isValid())
                    item->setBackground(fill);
                const QColor colour(style.value("text").toString());
                if (colour.isValid())
                    item->setForeground(colour);
                if (style.value("bold").toBool()) {
                    QFont font = item->font();
                    font.setBold(true);
                    item->setFont(font);
                }
            }
            m_table->setItem(r, c, item);
        }
        if (merged) {
            auto* count = new QTableWidgetItem(locale.toString(row.value("count").toInt()));
            count->setTextAlignment(Qt::AlignRight | Qt::AlignVCenter);
            count->setFlags(groupRow ? Qt::ItemIsEnabled : (Qt::ItemIsSelectable | Qt::ItemIsEnabled));
            m_table->setItem(r, int(m_columns.size()), count);
        }
    }
    // The total row: sums of the summed quantities (and the element count when merged).
    QFont bold = m_table->font();
    bold.setBold(true);
    for (int c = 0; c < headers.size(); ++c) {
        const QJsonValue v = c < totals.size() ? totals[c] : QJsonValue(data.value("count").toInt());
        auto* item = new QTableWidgetItem(c == 0 && (v.isNull() || v.isUndefined()) ? tr("Total") : text(v, kinds[c]));
        item->setFont(bold);
        item->setFlags(Qt::ItemIsEnabled);
        if (c == 0)
            item->setData(KindRole, QStringLiteral("total"));
        if (kinds[c] != QLatin1String("text"))
            item->setTextAlignment(Qt::AlignRight | Qt::AlignVCenter);
        m_table->setItem(totalRow, c, item);
    }
    m_table->resizeColumnsToContents();
    m_seconds = data.value("seconds").toDouble();
    m_status->setText(tr("%n element(s)", nullptr, data.value("count").toInt())
        + (merged ? QStringLiteral(" · ") + tr("%n row(s)", nullptr, m_rows) : QString()));
    m_filling = false;
}

void SchedulesDialog::onItemChanged(QTableWidgetItem* item)
{
    const QTableWidgetItem* first = item ? m_table->item(item->row(), 0) : nullptr;
    if (m_filling || !item || !first || first->data(KindRole).toString() != QLatin1String("data"))
        return;
    const QJsonObject field = item->data(FieldRole).toJsonObject();
    const QStringList guids = guidsOfRow(item->row());
    if (field.isEmpty() || guids.isEmpty())
        return;
    const QJsonObject r = bridge("set_schedule_value",
        {compact(QJsonArray::fromStringList(guids)), compact(field), compact(QJsonValue(item->text()))});
    if (!r.value("ok").toBool())
        QMessageBox::warning(this, tr("Could not change it"), r.value("error").toString());
    emit edited(r);
    const int row = item->row();
    QTimer::singleShot(0, this, [this, row] {
        refresh();
        if (row < m_table->rowCount() - 1) {
            m_filling = true; // keep the row selected without re-selecting its elements
            m_table->selectRow(row);
            m_filling = false;
        }
    });
}

void SchedulesDialog::editScheme(bool create)
{
    QJsonObject s;
    if (create) {
        s = QJsonObject{{"name", tr("New schedule")}, {"classes", QJsonArray{QStringLiteral("IfcWall")}},
            {"fields", QJsonArray{QJsonObject{{"source", "attribute"}, {"name", "Name"}},
                           QJsonObject{{"source", "info"}, {"name", "type"}},
                           QJsonObject{{"source", "quantity"}, {"name", "count"}}}},
            {"group_by", QJsonArray{QStringLiteral("info:type")}}};
    } else {
        for (const QJsonValue& v : std::as_const(m_schemes))
            if (v.toObject().value("id").toString() == currentScheme())
                s = v.toObject();
        if (s.value("builtin").toBool() && !s.value("modified").toBool())
            s["name"] = translatedSchemeName(s.value("name").toString());
    }
    ScheduleSchemeDialog dialog(s, this);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonObject changed = dialog.scheme();
    if (!create)
        changed["id"] = currentScheme();
    const QJsonObject r = bridge("save_schedule_scheme", {compact(changed)});
    if (!r.value("ok").toBool()) {
        QMessageBox::warning(this, tr("Could not save the schedule"), r.value("error").toString());
        return;
    }
    emit edited(QJsonObject{{"ok", true}}); // the project settings changed: unsaved work
    showScheme(r.value("id").toString());
}

void SchedulesDialog::deleteScheme()
{
    const QString id = currentScheme();
    const QJsonObject r = bridge("delete_schedule_scheme", {id});
    if (!r.value("ok").toBool())
        return;
    emit edited(QJsonObject{{"ok", true}});
    showScheme(id); // a built-in one comes back as it was; a custom one is gone
}

void SchedulesDialog::exportSchedule()
{
    QString filter;
    const QString path = QFileDialog::getSaveFileName(this, tr("Export schedule"), m_scheme->currentText() + QStringLiteral(".xlsx"),
        tr("Excel workbooks (*.xlsx)") + QStringLiteral(";;") + tr("CSV files (*.csv)"), &filter);
    if (path.isEmpty())
        return;
    const QJsonObject r = bridge("export_schedule",
        {currentScheme(), m_merge->isChecked() ? QStringLiteral("true") : QStringLiteral("false"), path});
    m_status->setText(r.value("ok").toBool() ? tr("Schedule saved to %1").arg(path)
                                             : tr("Could not export it: %1").arg(r.value("error").toString()));
}

// ---------------------------------------------------------------- the scheme editor

ScheduleSchemeDialog::ScheduleSchemeDialog(const QJsonObject& scheme, QWidget* parent)
    : QDialog(parent)
    , m_scheme(scheme)
    , m_name(new QLineEdit(scheme.value("name").toString(), this))
    , m_classes(new QListWidget(this))
    , m_available(new QListWidget(this))
    , m_fields(new QListWidget(this))
{
    setObjectName(QStringLiteral("scheduleSchemeDialog"));
    setWindowTitle(tr("Schedule scheme"));
    QStringList chosen;
    for (const QJsonValue& c : scheme.value("classes").toArray())
        chosen << c.toString();
    // The model's classes (with counts) plus the scheme's own, so a class not in the model stays.
    QStringList names;
    for (const QJsonValue& v : bridge("schedule_classes").value("classes").toArray()) {
        const QJsonObject c = v.toObject();
        auto* item = new QListWidgetItem(QStringLiteral("%1 (%2)").arg(c.value("name").toString()).arg(c.value("count").toInt()), m_classes);
        item->setData(Qt::UserRole, c.value("name").toString());
        names << c.value("name").toString();
    }
    for (const QString& c : std::as_const(chosen))
        if (!names.contains(c))
            (new QListWidgetItem(c, m_classes))->setData(Qt::UserRole, c);
    for (int i = 0; i < m_classes->count(); ++i) {
        QListWidgetItem* item = m_classes->item(i);
        item->setFlags(item->flags() | Qt::ItemIsUserCheckable);
        item->setCheckState(chosen.contains(item->data(Qt::UserRole).toString()) ? Qt::Checked : Qt::Unchecked);
    }
    QStringList group;
    for (const QJsonValue& g : scheme.value("group_by").toArray())
        group << g.toString();
    const QJsonObject defaults = bridge("schedule_schemes").value("labels").toObject(); // field key -> English label
    for (const QJsonValue& v : scheme.value("fields").toArray()) {
        const QJsonObject f = v.toObject();
        const QString label = f.value("label").toString();
        const QString text = !label.isEmpty() ? label
            : SchedulesDialog::translatedLabel(defaults.value(fieldKey(f)).toString(f.value("name").toString()));
        auto* item = new QListWidgetItem(text, m_fields);
        item->setData(Qt::UserRole, f);
        item->setData(ShownRole, text);
        item->setFlags(item->flags() | Qt::ItemIsUserCheckable | Qt::ItemIsEditable);
        item->setCheckState(group.contains(fieldKey(f)) ? Qt::Checked : Qt::Unchecked);
        item->setToolTip(fieldKey(f));
    }
    m_fields->setToolTip(tr("Fields in column order. Ticked fields are what identical items share when merging; "
                            "double-click a field to rename its column"));
    m_available->setToolTip(tr("Double-click a field to add it"));

    auto* add = new QPushButton(tr("Add →"), this);
    auto* remove = new QPushButton(tr("Remove"), this);
    auto* up = new QPushButton(tr("Up"), this);
    auto* down = new QPushButton(tr("Down"), this);
    auto* middle = new QVBoxLayout;
    middle->addStretch();
    for (QPushButton* b : {add, remove, up, down})
        middle->addWidget(b);
    middle->addStretch();
    auto* lists = new QHBoxLayout;
    auto* left = new QVBoxLayout;
    left->addWidget(new QLabel(tr("Classes:"), this));
    left->addWidget(m_classes);
    auto* centre = new QVBoxLayout;
    centre->addWidget(new QLabel(tr("Available fields:"), this));
    centre->addWidget(m_available);
    auto* right = new QVBoxLayout;
    right->addWidget(new QLabel(tr("Schedule fields:"), this));
    right->addWidget(m_fields);
    auto* formula = new QPushButton(tr("Formula..."), this); // D181
    formula->setToolTip(tr("A calculated column: reference other fields in braces, e.g. {quantity:volume} * 2"));
    right->addWidget(formula);
    connect(formula, &QPushButton::clicked, this, [this] {
        bool ok = false;
        const QString expression = QInputDialog::getText(this, tr("Calculated field"),
            tr("Expression (field references in braces, e.g. {quantity:volume} * 2):"),
            QLineEdit::Normal, QString(), &ok);
        if (!ok || expression.trimmed().isEmpty())
            return;
        const QString label = QInputDialog::getText(this, tr("Calculated field"), tr("Column label:"),
                                                    QLineEdit::Normal, tr("Calculated"), &ok);
        if (!ok)
            return;
        const QString shown = label.trimmed().isEmpty() ? expression.trimmed() : label.trimmed();
        const QJsonObject f{{"source", "formula"}, {"name", expression.trimmed()}, {"label", label.trimmed()}};
        auto* item = new QListWidgetItem(shown, m_fields);
        item->setData(Qt::UserRole, f);
        item->setData(ShownRole, shown);
        item->setFlags(item->flags() | Qt::ItemIsUserCheckable | Qt::ItemIsEditable);
        item->setCheckState(Qt::Unchecked);
        item->setToolTip(QStringLiteral("formula:%1").arg(expression.trimmed()));
        reloadFormatFields();
    });
    lists->addLayout(left, 1);
    lists->addLayout(centre, 2);
    lists->addLayout(middle);
    lists->addLayout(right, 2);

    m_tabs = new QTabWidget(this);
    m_tabs->setObjectName(QStringLiteral("scheduleSchemeTabs"));
    auto* fieldsPage = new QWidget(this);
    auto* fieldsLayout = new QVBoxLayout(fieldsPage);
    fieldsLayout->addLayout(lists, 1);
    m_tabs->addTab(fieldsPage, tr("Fields"));

    // ---------------------------------------------------------------- filters (W5.1)
    auto* filtersPage = new QWidget(this);
    auto* filtersLayout = new QVBoxLayout(filtersPage);
    auto* filterTop = new QHBoxLayout;
    filterTop->addWidget(new QLabel(tr("Match:"), this));
    m_filterOp = new QComboBox(this);
    m_filterOp->setObjectName(QStringLiteral("scheduleFilterOp"));
    m_filterOp->addItem(tr("All rules (AND)"), QStringLiteral("and"));
    m_filterOp->addItem(tr("Any rule (OR)"), QStringLiteral("or"));
    filterTop->addWidget(m_filterOp);
    filterTop->addStretch();
    filtersLayout->addLayout(filterTop);
    m_filterRules = new QTableWidget(0, 3, this);
    m_filterRules->setObjectName(QStringLiteral("scheduleFilterRules"));
    m_filterRules->setHorizontalHeaderLabels({tr("Field"), tr("Condition"), tr("Value")});
    m_filterRules->horizontalHeader()->setStretchLastSection(true);
    m_filterRules->verticalHeader()->setVisible(false);
    m_filterRules->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_filterRules->setSelectionMode(QAbstractItemView::SingleSelection);
    m_filterRules->setEditTriggers(QAbstractItemView::NoEditTriggers);
    filtersLayout->addWidget(m_filterRules, 1);
    auto* filterForm = new QHBoxLayout;
    m_filterField = new QComboBox(this);
    m_filterField->setObjectName(QStringLiteral("scheduleFilterField"));
    m_filterCondition = new QComboBox(this);
    m_filterCondition->setObjectName(QStringLiteral("scheduleFilterCondition"));
    m_filterValue = new QLineEdit(this);
    m_filterValue->setObjectName(QStringLiteral("scheduleFilterValue"));
    m_filterValue->setPlaceholderText(tr("Value"));
    auto* filterAdd = new QPushButton(tr("Add"), this);
    filterAdd->setObjectName(QStringLiteral("scheduleFilterAdd"));
    auto* filterUpdate = new QPushButton(tr("Update"), this);
    filterUpdate->setObjectName(QStringLiteral("scheduleFilterUpdate"));
    auto* filterRemove = new QPushButton(tr("Remove"), this);
    filterRemove->setObjectName(QStringLiteral("scheduleFilterRemove"));
    filterForm->addWidget(m_filterField);
    filterForm->addWidget(m_filterCondition);
    filterForm->addWidget(m_filterValue, 1);
    filterForm->addWidget(filterAdd);
    filterForm->addWidget(filterUpdate);
    filterForm->addWidget(filterRemove);
    filtersLayout->addLayout(filterForm);
    m_tabs->addTab(filtersPage, tr("Filters"));
    connect(filterAdd, &QPushButton::clicked, this, &ScheduleSchemeDialog::addFilterRule);
    connect(filterUpdate, &QPushButton::clicked, this, &ScheduleSchemeDialog::updateFilterRule);
    connect(filterRemove, &QPushButton::clicked, this, &ScheduleSchemeDialog::removeFilterRule);
    connect(m_filterRules, &QTableWidget::itemSelectionChanged, this, [this] {
        const int row = m_filterRules->currentRow();
        if (row >= 0)
            loadFilterRule(row);
    });
    connect(m_filterField, &QComboBox::currentIndexChanged, this, [this] {
        updateOperators(m_filterField, m_filterCondition);
    });
    connect(m_filterCondition, &QComboBox::currentIndexChanged, this, [this] {
        m_filterValue->setEnabled(!takesNoValue(m_filterCondition->currentData().toString()));
    });

    // ---------------------------------------------------------------- sorting and grouping (W5.2)
    auto* sortPage = new QWidget(this);
    auto* sortLayout = new QVBoxLayout(sortPage);
    m_sortKeys = new QTableWidget(0, 2, this);
    m_sortKeys->setObjectName(QStringLiteral("scheduleSortKeys"));
    m_sortKeys->setHorizontalHeaderLabels({tr("Field"), tr("Order")});
    m_sortKeys->horizontalHeader()->setStretchLastSection(true);
    m_sortKeys->verticalHeader()->setVisible(false);
    m_sortKeys->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_sortKeys->setSelectionMode(QAbstractItemView::SingleSelection);
    m_sortKeys->setEditTriggers(QAbstractItemView::NoEditTriggers);
    sortLayout->addWidget(m_sortKeys, 1);
    auto* sortForm = new QHBoxLayout;
    m_sortField = new QComboBox(this);
    m_sortField->setObjectName(QStringLiteral("scheduleSortField"));
    m_sortOrder = new QComboBox(this);
    m_sortOrder->setObjectName(QStringLiteral("scheduleSortOrder"));
    m_sortOrder->addItem(tr("Ascending"), false);
    m_sortOrder->addItem(tr("Descending"), true);
    auto* sortAdd = new QPushButton(tr("Add"), this);
    sortAdd->setObjectName(QStringLiteral("scheduleSortAdd"));
    auto* sortUpdate = new QPushButton(tr("Update"), this);
    sortUpdate->setObjectName(QStringLiteral("scheduleSortUpdate"));
    auto* sortRemove = new QPushButton(tr("Remove"), this);
    sortRemove->setObjectName(QStringLiteral("scheduleSortRemove"));
    sortForm->addWidget(m_sortField, 1);
    sortForm->addWidget(m_sortOrder);
    sortForm->addWidget(sortAdd);
    sortForm->addWidget(sortUpdate);
    sortForm->addWidget(sortRemove);
    sortLayout->addLayout(sortForm);
    m_groupHeaders = new QCheckBox(tr("Group headers"), this);
    m_groupHeaders->setObjectName(QStringLiteral("scheduleGroupHeaders"));
    m_groupFooters = new QCheckBox(tr("Group footers"), this);
    m_groupFooters->setObjectName(QStringLiteral("scheduleGroupFooters"));
    m_groupTotals = new QCheckBox(tr("Group totals"), this);
    m_groupTotals->setObjectName(QStringLiteral("scheduleGroupTotals"));
    auto* groupRow = new QHBoxLayout;
    groupRow->addWidget(m_groupHeaders);
    groupRow->addWidget(m_groupFooters);
    groupRow->addWidget(m_groupTotals);
    groupRow->addStretch();
    sortLayout->addLayout(groupRow);
    auto* groupHint = new QLabel(tr("Group fields are the ticked fields in the Fields tab."), this);
    groupHint->setWordWrap(true);
    sortLayout->addWidget(groupHint);
    sortLayout->addStretch();
    m_tabs->addTab(sortPage, tr("Sorting/Grouping"));
    connect(sortAdd, &QPushButton::clicked, this, &ScheduleSchemeDialog::addSortKey);
    connect(sortUpdate, &QPushButton::clicked, this, &ScheduleSchemeDialog::updateSortKey);
    connect(sortRemove, &QPushButton::clicked, this, &ScheduleSchemeDialog::removeSortKey);
    connect(m_sortKeys, &QTableWidget::itemSelectionChanged, this, [this] {
        const int row = m_sortKeys->currentRow();
        if (row >= 0)
            loadSortKey(row);
    });

    // ---------------------------------------------------------------- conditional formatting (W5.3)
    auto* formatPage = new QWidget(this);
    auto* formatLayout = new QVBoxLayout(formatPage);
    m_formatRules = new QTableWidget(0, 4, this);
    m_formatRules->setObjectName(QStringLiteral("scheduleFormatRules"));
    m_formatRules->setHorizontalHeaderLabels({tr("Field"), tr("Condition"), tr("Value"), tr("Style")});
    m_formatRules->horizontalHeader()->setStretchLastSection(true);
    m_formatRules->verticalHeader()->setVisible(false);
    m_formatRules->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_formatRules->setSelectionMode(QAbstractItemView::SingleSelection);
    m_formatRules->setEditTriggers(QAbstractItemView::NoEditTriggers);
    formatLayout->addWidget(m_formatRules, 1);
    auto* formatForm = new QHBoxLayout;
    m_formatField = new QComboBox(this);
    m_formatField->setObjectName(QStringLiteral("scheduleFormatField"));
    m_formatCondition = new QComboBox(this);
    m_formatCondition->setObjectName(QStringLiteral("scheduleFormatCondition"));
    m_formatValue = new QLineEdit(this);
    m_formatValue->setObjectName(QStringLiteral("scheduleFormatValue"));
    m_formatValue->setPlaceholderText(tr("Value"));
    m_formatFill = new QPushButton(tr("Fill"), this);
    m_formatFill->setObjectName(QStringLiteral("scheduleFormatFill"));
    m_formatText = new QPushButton(tr("Text"), this);
    m_formatText->setObjectName(QStringLiteral("scheduleFormatText"));
    m_formatBold = new QCheckBox(tr("Bold"), this);
    m_formatBold->setObjectName(QStringLiteral("scheduleFormatBold"));
    auto* formatClear = new QPushButton(tr("No colour"), this);
    formatClear->setObjectName(QStringLiteral("scheduleFormatClear"));
    auto* formatAdd = new QPushButton(tr("Add"), this);
    formatAdd->setObjectName(QStringLiteral("scheduleFormatAdd"));
    auto* formatUpdate = new QPushButton(tr("Update"), this);
    formatUpdate->setObjectName(QStringLiteral("scheduleFormatUpdate"));
    auto* formatRemove = new QPushButton(tr("Remove"), this);
    formatRemove->setObjectName(QStringLiteral("scheduleFormatRemove"));
    formatForm->addWidget(m_formatField);
    formatForm->addWidget(m_formatCondition);
    formatForm->addWidget(m_formatValue, 1);
    formatForm->addWidget(m_formatFill);
    formatForm->addWidget(m_formatText);
    formatForm->addWidget(m_formatBold);
    formatForm->addWidget(formatClear);
    formatForm->addWidget(formatAdd);
    formatForm->addWidget(formatUpdate);
    formatForm->addWidget(formatRemove);
    formatLayout->addLayout(formatForm);
    m_tabs->addTab(formatPage, tr("Formatting"));

    // W5.8: a live preview of the scheme as edited.
    auto* previewPage = new QWidget(this);
    auto* previewLayout = new QVBoxLayout(previewPage);
    auto* previewBar = new QHBoxLayout;
    previewBar->addStretch(1);
    auto* previewRefresh = new QPushButton(tr("Refresh"), previewPage);
    previewRefresh->setObjectName(QStringLiteral("schedulePreviewRefresh"));
    previewBar->addWidget(previewRefresh);
    previewLayout->addLayout(previewBar);
    m_preview = new QTableWidget(0, 0, this);
    m_preview->setObjectName(QStringLiteral("schedulePreview"));
    m_preview->horizontalHeader()->setStretchLastSection(true);
    m_preview->verticalHeader()->setVisible(false);
    previewLayout->addWidget(m_preview);
    m_previewTab = m_tabs->addTab(previewPage, tr("Preview"));
    connect(previewRefresh, &QPushButton::clicked, this, &ScheduleSchemeDialog::refreshPreview);
    connect(m_tabs, &QTabWidget::currentChanged, this, [this](int index) {
        if (index == m_previewTab)
            refreshPreview();
    });
    connect(formatAdd, &QPushButton::clicked, this, &ScheduleSchemeDialog::addFormatRule);
    connect(formatUpdate, &QPushButton::clicked, this, &ScheduleSchemeDialog::updateFormatRule);
    connect(formatRemove, &QPushButton::clicked, this, &ScheduleSchemeDialog::removeFormatRule);
    connect(m_formatRules, &QTableWidget::itemSelectionChanged, this, [this] {
        const int row = m_formatRules->currentRow();
        if (row >= 0)
            loadFormatRule(row);
    });
    connect(m_formatField, &QComboBox::currentIndexChanged, this, [this] {
        updateOperators(m_formatField, m_formatCondition);
    });
    connect(m_formatCondition, &QComboBox::currentIndexChanged, this, [this] {
        m_formatValue->setEnabled(!takesNoValue(m_formatCondition->currentData().toString()));
    });
    connect(m_formatFill, &QPushButton::clicked, this, [this] {
        const QColor colour = QColorDialog::getColor(m_fill.isEmpty() ? QColor(Qt::white) : QColor(m_fill),
                                                     this, tr("Fill colour"));
        if (colour.isValid()) {
            m_fill = colour.name();
            setSwatch(m_formatFill, m_fill);
        }
    });
    connect(m_formatText, &QPushButton::clicked, this, [this] {
        const QColor colour = QColorDialog::getColor(m_text.isEmpty() ? QColor(Qt::black) : QColor(m_text),
                                                     this, tr("Text colour"));
        if (colour.isValid()) {
            m_text = colour.name();
            setSwatch(m_formatText, m_text);
        }
    });
    connect(formatClear, &QPushButton::clicked, this, [this] {
        m_fill.clear();
        m_text.clear();
        setSwatch(m_formatFill, m_fill);
        setSwatch(m_formatText, m_text);
    });

    auto* form = new QFormLayout;
    form->addRow(tr("Name:"), m_name);
    m_embedded = new QComboBox(this);
    m_embedded->setObjectName(QStringLiteral("scheduleEmbeddedChoice"));
    m_embedded->addItem(tr("None"), QString());
    for (const QJsonValue& v : bridge("schedule_schemes").value("schemes").toArray()) {
        const QJsonObject candidate = v.toObject();
        if (!m_scheme.value("id").toString().isEmpty()
                && candidate.value("id").toString() == m_scheme.value("id").toString())
            continue;
        m_embedded->addItem(SchedulesDialog::translatedSchemeName(candidate.value("name").toString()),
                            candidate.value("id").toString());
    }
    m_embedded->setCurrentIndex(qMax(0, m_embedded->findData(m_scheme.value("embedded").toString())));
    form->addRow(tr("Embedded schedule:"), m_embedded);
    // D92: the schedule's own unit and the smallest opening it deducts.
    m_unit = new QComboBox(this);
    m_unit->setObjectName(QStringLiteral("scheduleUnit"));
    m_unit->addItem(QStringLiteral("m"), QStringLiteral("m"));
    m_unit->addItem(QStringLiteral("cm"), QStringLiteral("cm"));
    m_unit->addItem(QStringLiteral("mm"), QStringLiteral("mm"));
    const QString unit = scheme.value("unit").toString();
    m_unit->setCurrentIndex(qMax(0, m_unit->findData(unit.isEmpty() ? QStringLiteral("m") : unit)));
    m_minOpeningArea = new QDoubleSpinBox(this);
    m_minOpeningArea->setObjectName(QStringLiteral("minOpeningArea"));
    m_minOpeningArea->setRange(0.0, 100.0);
    m_minOpeningArea->setDecimals(3);
    m_minOpeningArea->setSuffix(tr(" m²"));
    m_minOpeningArea->setValue(scheme.value("min_opening_area").toDouble(0.0));
    m_minOpeningArea->setToolTip(tr("Openings smaller than this are not taken out of the host's areas (0: deduct all)"));
    form->addRow(tr("Units:"), m_unit);
    form->addRow(tr("Smallest opening to deduct:"), m_minOpeningArea);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, this);
    auto* layout = new QVBoxLayout(this);
    layout->addLayout(form);
    layout->addWidget(m_tabs, 1);
    layout->addWidget(buttons);
    resize(980, 620);

    connect(buttons, &QDialogButtonBox::accepted, this, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
    connect(m_classes, &QListWidget::itemChanged, this, [this] { reloadFields(); });
    connect(add, &QPushButton::clicked, this, &ScheduleSchemeDialog::addField);
    connect(m_available, &QListWidget::itemDoubleClicked, this, &ScheduleSchemeDialog::addField);
    connect(remove, &QPushButton::clicked, this, [this] {
        delete m_fields->currentItem();
        reloadFormatFields();
    });
    auto move = [this](int by) {
        const int row = m_fields->currentRow();
        if (row < 0 || row + by < 0 || row + by >= m_fields->count())
            return;
        QListWidgetItem* item = m_fields->takeItem(row);
        m_fields->insertItem(row + by, item);
        m_fields->setCurrentRow(row + by);
        reloadFormatFields();
    };
    connect(up, &QPushButton::clicked, this, [move] { move(-1); });
    connect(down, &QPushButton::clicked, this, [move] { move(1); });
    reloadFields();

    // Load the saved rules into the tables. The forms add one row at a time, so the same code path is used
    // for new and existing schemes.
    const QJsonObject filters = scheme.value("filters").toObject();
    m_filterOp->setCurrentIndex(qMax(0, m_filterOp->findData(filters.value("op").toString(QStringLiteral("and")))));
    for (const QJsonValue& v : filters.value("rules").toArray()) {
        const QJsonObject rule = v.toObject();
        selectField(m_filterField, rule.value("field").toObject());
        m_filterCondition->setCurrentIndex(qMax(0, m_filterCondition->findData(rule.value("op").toString())));
        m_filterValue->setText(valueText(rule.value("value")));
        addFilterRule();
    }
    for (const QJsonValue& v : scheme.value("sort").toArray()) {
        const QJsonObject key = v.toObject();
        selectField(m_sortField, key.value("field").toObject());
        m_sortOrder->setCurrentIndex(qMax(0, m_sortOrder->findData(key.value("descending").toBool())));
        addSortKey();
    }
    const QJsonObject grouping = scheme.value("grouping").toObject();
    m_groupHeaders->setChecked(grouping.value("headers").toBool());
    m_groupFooters->setChecked(grouping.value("footers").toBool());
    m_groupTotals->setChecked(grouping.value("totals").toBool());
    for (const QJsonValue& v : scheme.value("formatting").toArray()) {
        const QJsonObject group = v.toObject();
        selectField(m_formatField, group.value("field").toObject());
        for (const QJsonValue& rv : group.value("rules").toArray()) {
            const QJsonObject rule = rv.toObject();
            const QJsonObject style = rule.value("style").toObject();
            m_formatCondition->setCurrentIndex(qMax(0, m_formatCondition->findData(rule.value("op").toString())));
            m_formatValue->setText(valueText(rule.value("value")));
            m_fill = style.value("fill").toString();
            m_text = style.value("text").toString();
            m_formatBold->setChecked(style.value("bold").toBool());
            setSwatch(m_formatFill, m_fill);
            setSwatch(m_formatText, m_text);
            addFormatRule();
        }
    }
}

QJsonObject ScheduleSchemeDialog::bridge(const char* fn, const QStringList& args) const
{
    QString error;
    return PythonEngine::instance().callJson(fn, args, &error).object();
}

void ScheduleSchemeDialog::reloadFields()
{
    QJsonArray classes;
    for (int i = 0; i < m_classes->count(); ++i)
        if (m_classes->item(i)->checkState() == Qt::Checked)
            classes << m_classes->item(i)->data(Qt::UserRole).toString();
    m_available->clear();
    for (const QJsonValue& v : bridge("schedule_fields", {QString::fromUtf8(QJsonDocument(classes).toJson(QJsonDocument::Compact))})
             .value("fields").toArray()) {
        const QJsonObject f = v.toObject();
        const QString source = f.value("source").toString();
        const QString text = source == QLatin1String("property")
            ? QStringLiteral("%1 · %2").arg(f.value("pset").toString(), f.value("name").toString())
            : SchedulesDialog::translatedLabel(f.value("label").toString());
        auto* item = new QListWidgetItem(text, m_available);
        QJsonObject plain{{"source", source}, {"name", f.value("name")}};
        if (f.contains("pset"))
            plain["pset"] = f.value("pset");
        item->setData(Qt::UserRole, plain);
        item->setToolTip(f.value("key").toString());
    }
    reloadConditionFields();
    reloadFormatFields();
}

void ScheduleSchemeDialog::addField()
{
    for (QListWidgetItem* a : m_available->selectedItems()) {
        auto* item = new QListWidgetItem(a->text(), m_fields);
        item->setData(Qt::UserRole, a->data(Qt::UserRole));
        item->setData(ShownRole, a->text());
        item->setFlags(item->flags() | Qt::ItemIsUserCheckable | Qt::ItemIsEditable);
        item->setCheckState(Qt::Unchecked);
        item->setToolTip(a->toolTip());
    }
    reloadFormatFields();
}

QJsonObject ScheduleSchemeDialog::currentField(QComboBox* combo) const
{
    return combo ? combo->currentData().toJsonObject() : QJsonObject();
}

void ScheduleSchemeDialog::updateOperators(QComboBox* field, QComboBox* op)
{
    if (!field || !op)
        return;
    const QString kind = currentField(field).value("kind").toString(QStringLiteral("text"));
    const QString previous = op->currentData().toString();
    op->clear();
    for (const QString& code : operatorsFor(kind))
        op->addItem(conditionLabel(code), code);
    const int i = op->findData(previous);
    op->setCurrentIndex(i >= 0 ? i : 0);
}

QJsonValue ScheduleSchemeDialog::conditionValue(const QJsonObject& field, const QString& op,
                                                const QString& text) const
{
    const QString trimmed = text.trimmed();
    if (takesNoValue(op))
        return QJsonValue();
    const QString kind = field.value("kind").toString(QStringLiteral("text"));
    const bool numeric = kind == QLatin1String("number") || op == QLatin1String("gt") || op == QLatin1String("gte") ||
                         op == QLatin1String("lt") || op == QLatin1String("lte");
    if (numeric) {
        bool ok = false;
        const double value = trimmed.toDouble(&ok);
        if (ok)
            return value;
    }
    if (kind == QLatin1String("bool")) {
        if (trimmed.compare(QLatin1String("true"), Qt::CaseInsensitive) == 0)
            return true;
        if (trimmed.compare(QLatin1String("false"), Qt::CaseInsensitive) == 0)
            return false;
    }
    return trimmed;
}

void ScheduleSchemeDialog::addFilterRule()
{
    const QJsonObject field = currentField(m_filterField);
    const QString op = m_filterCondition ? m_filterCondition->currentData().toString() : QString();
    if (field.isEmpty() || op.isEmpty())
        return;
    QJsonObject rule;
    rule["field"] = plainField(field);
    rule["op"] = op;
    if (!takesNoValue(op))
        rule["value"] = conditionValue(field, op, m_filterValue->text());
    const int row = m_filterRules->rowCount();
    m_filterRules->insertRow(row);
    auto* first = new QTableWidgetItem(fieldLabel(field));
    first->setData(Qt::UserRole, rule);
    m_filterRules->setItem(row, 0, first);
    m_filterRules->setItem(row, 1, new QTableWidgetItem(conditionLabel(op)));
    m_filterRules->setItem(row, 2, new QTableWidgetItem(valueText(rule.value("value"))));
    m_filterValue->clear();
    m_filterRules->selectRow(row);
}

void ScheduleSchemeDialog::updateFilterRule()
{
    const int row = m_filterRules->currentRow();
    if (row < 0) {
        addFilterRule();
        return;
    }
    const QJsonObject field = currentField(m_filterField);
    const QString op = m_filterCondition->currentData().toString();
    if (field.isEmpty() || op.isEmpty())
        return;
    QJsonObject rule;
    rule["field"] = plainField(field);
    rule["op"] = op;
    if (!takesNoValue(op))
        rule["value"] = conditionValue(field, op, m_filterValue->text());
    QTableWidgetItem* first = m_filterRules->item(row, 0);
    if (!first)
        return;
    first->setText(fieldLabel(field));
    first->setData(Qt::UserRole, rule);
    m_filterRules->item(row, 1)->setText(conditionLabel(op));
    m_filterRules->item(row, 2)->setText(valueText(rule.value("value")));
}

void ScheduleSchemeDialog::removeFilterRule()
{
    const int row = m_filterRules->currentRow();
    if (row >= 0)
        m_filterRules->removeRow(row);
}

void ScheduleSchemeDialog::loadFilterRule(int row)
{
    const QTableWidgetItem* first = m_filterRules->item(row, 0);
    if (!first)
        return;
    const QJsonObject rule = first->data(Qt::UserRole).toJsonObject();
    selectField(m_filterField, rule.value("field").toObject());
    updateOperators(m_filterField, m_filterCondition);
    m_filterCondition->setCurrentIndex(qMax(0, m_filterCondition->findData(rule.value("op").toString())));
    m_filterValue->setText(valueText(rule.value("value")));
    m_filterValue->setEnabled(!takesNoValue(m_filterCondition->currentData().toString()));
}

void ScheduleSchemeDialog::addSortKey()
{
    const QJsonObject field = currentField(m_sortField);
    if (field.isEmpty())
        return;
    QJsonObject key;
    key["field"] = plainField(field);
    key["descending"] = m_sortOrder->currentData().toBool();
    const int row = m_sortKeys->rowCount();
    m_sortKeys->insertRow(row);
    auto* first = new QTableWidgetItem(fieldLabel(field));
    first->setData(Qt::UserRole, key);
    m_sortKeys->setItem(row, 0, first);
    m_sortKeys->setItem(row, 1, new QTableWidgetItem(m_sortOrder->currentText()));
    m_sortKeys->selectRow(row);
}

void ScheduleSchemeDialog::updateSortKey()
{
    const int row = m_sortKeys->currentRow();
    if (row < 0) {
        addSortKey();
        return;
    }
    const QJsonObject field = currentField(m_sortField);
    if (field.isEmpty())
        return;
    QJsonObject key;
    key["field"] = plainField(field);
    key["descending"] = m_sortOrder->currentData().toBool();
    QTableWidgetItem* first = m_sortKeys->item(row, 0);
    if (!first)
        return;
    first->setText(fieldLabel(field));
    first->setData(Qt::UserRole, key);
    m_sortKeys->item(row, 1)->setText(m_sortOrder->currentText());
}

void ScheduleSchemeDialog::removeSortKey()
{
    const int row = m_sortKeys->currentRow();
    if (row >= 0)
        m_sortKeys->removeRow(row);
}

void ScheduleSchemeDialog::loadSortKey(int row)
{
    const QTableWidgetItem* first = m_sortKeys->item(row, 0);
    if (!first)
        return;
    const QJsonObject key = first->data(Qt::UserRole).toJsonObject();
    selectField(m_sortField, key.value("field").toObject());
    m_sortOrder->setCurrentIndex(qMax(0, m_sortOrder->findData(key.value("descending").toBool())));
}

void ScheduleSchemeDialog::setSwatch(QPushButton* button, const QString& colour)
{
    if (!button)
        return;
    if (colour.isEmpty()) {
        button->setStyleSheet(QString());
        button->setText(button == m_formatFill ? tr("Fill") : tr("Text"));
        return;
    }
    button->setStyleSheet(QStringLiteral("background:%1; border:1px solid #888;").arg(colour));
    button->setText(colour);
}

void ScheduleSchemeDialog::addFormatRule()
{
    const QJsonObject field = currentField(m_formatField);
    const QString op = m_formatCondition ? m_formatCondition->currentData().toString() : QString();
    if (field.isEmpty() || op.isEmpty())
        return;
    QJsonObject style;
    style["fill"] = m_fill;
    style["text"] = m_text;
    style["bold"] = m_formatBold->isChecked();
    QJsonObject rule;
    rule["op"] = op;
    if (!takesNoValue(op))
        rule["value"] = conditionValue(field, op, m_formatValue->text());
    rule["style"] = style;
    QJsonObject wrapper;
    wrapper["field"] = plainField(field);
    wrapper["rule"] = rule;
    const int row = m_formatRules->rowCount();
    m_formatRules->insertRow(row);
    auto* first = new QTableWidgetItem(fieldLabel(field));
    first->setData(Qt::UserRole, wrapper);
    m_formatRules->setItem(row, 0, first);
    m_formatRules->setItem(row, 1, new QTableWidgetItem(conditionLabel(op)));
    m_formatRules->setItem(row, 2, new QTableWidgetItem(valueText(rule.value("value"))));
    m_formatRules->setItem(row, 3, new QTableWidgetItem(styleText(style)));
    m_formatValue->clear();
    m_formatRules->selectRow(row);
}

void ScheduleSchemeDialog::updateFormatRule()
{
    const int row = m_formatRules->currentRow();
    if (row < 0) {
        addFormatRule();
        return;
    }
    const QJsonObject field = currentField(m_formatField);
    const QString op = m_formatCondition->currentData().toString();
    if (field.isEmpty() || op.isEmpty())
        return;
    QJsonObject style;
    style["fill"] = m_fill;
    style["text"] = m_text;
    style["bold"] = m_formatBold->isChecked();
    QJsonObject rule;
    rule["op"] = op;
    if (!takesNoValue(op))
        rule["value"] = conditionValue(field, op, m_formatValue->text());
    rule["style"] = style;
    QJsonObject wrapper;
    wrapper["field"] = plainField(field);
    wrapper["rule"] = rule;
    QTableWidgetItem* first = m_formatRules->item(row, 0);
    if (!first)
        return;
    first->setText(fieldLabel(field));
    first->setData(Qt::UserRole, wrapper);
    m_formatRules->item(row, 1)->setText(conditionLabel(op));
    m_formatRules->item(row, 2)->setText(valueText(rule.value("value")));
    m_formatRules->item(row, 3)->setText(styleText(style));
}

void ScheduleSchemeDialog::removeFormatRule()
{
    const int row = m_formatRules->currentRow();
    if (row >= 0)
        m_formatRules->removeRow(row);
}

void ScheduleSchemeDialog::loadFormatRule(int row)
{
    const QTableWidgetItem* first = m_formatRules->item(row, 0);
    if (!first)
        return;
    const QJsonObject wrapper = first->data(Qt::UserRole).toJsonObject();
    const QJsonObject field = wrapper.value("field").toObject();
    const QJsonObject rule = wrapper.value("rule").toObject();
    const QJsonObject style = rule.value("style").toObject();
    selectField(m_formatField, field);
    updateOperators(m_formatField, m_formatCondition);
    m_formatCondition->setCurrentIndex(qMax(0, m_formatCondition->findData(rule.value("op").toString())));
    m_formatValue->setText(valueText(rule.value("value")));
    m_fill = style.value("fill").toString();
    m_text = style.value("text").toString();
    m_formatBold->setChecked(style.value("bold").toBool());
    setSwatch(m_formatFill, m_fill);
    setSwatch(m_formatText, m_text);
    m_formatValue->setEnabled(!takesNoValue(m_formatCondition->currentData().toString()));
}

void ScheduleSchemeDialog::reloadConditionFields()
{
    if (!m_filterField || !m_sortField)
        return;
    QJsonArray classes;
    for (int i = 0; i < m_classes->count(); ++i)
        if (m_classes->item(i)->checkState() == Qt::Checked)
            classes << m_classes->item(i)->data(Qt::UserRole).toString();
    const QJsonArray fields = bridge(
        "schedule_fields", {QString::fromUtf8(QJsonDocument(classes).toJson(QJsonDocument::Compact))})
        .value("fields").toArray();
    for (QComboBox* combo : {m_filterField, m_sortField}) {
        const QJsonObject current = combo->currentData().toJsonObject();
        combo->clear();
        for (const QJsonValue& v : fields) {
            const QJsonObject f = v.toObject();
            const QString text = f.value("source").toString() == QLatin1String("property")
                ? QStringLiteral("%1 · %2").arg(f.value("pset").toString(), f.value("name").toString())
                : SchedulesDialog::translatedLabel(f.value("label").toString());
            combo->addItem(text, f);
        }
        if (!current.isEmpty())
            selectField(combo, current);
    }
    updateOperators(m_filterField, m_filterCondition);
    m_filterValue->setEnabled(!takesNoValue(m_filterCondition->currentData().toString()));
}

void ScheduleSchemeDialog::reloadFormatFields()
{
    if (!m_formatField)
        return;
    QJsonArray classes;
    for (int i = 0; i < m_classes->count(); ++i)
        if (m_classes->item(i)->checkState() == Qt::Checked)
            classes << m_classes->item(i)->data(Qt::UserRole).toString();
    const QJsonArray available = bridge(
        "schedule_fields", {QString::fromUtf8(QJsonDocument(classes).toJson(QJsonDocument::Compact))})
        .value("fields").toArray();
    QHash<QString, QJsonObject> rich;
    for (const QJsonValue& v : available) {
        const QJsonObject f = v.toObject();
        rich.insert(fieldKey(f), f);
    }
    const QJsonObject current = m_formatField->currentData().toJsonObject();
    m_formatField->clear();
    for (int i = 0; i < m_fields->count(); ++i) {
        const QListWidgetItem* item = m_fields->item(i);
        QJsonObject field = item->data(Qt::UserRole).toJsonObject();
        const QString key = fieldKey(field);
        if (rich.contains(key))  // the rich field carries kind, label and key for the operator list
            field = rich.value(key);
        m_formatField->addItem(item->text(), field);
    }
    if (!current.isEmpty())
        selectField(m_formatField, current);
    updateOperators(m_formatField, m_formatCondition);
    m_formatValue->setEnabled(!takesNoValue(m_formatCondition->currentData().toString()));
}

QJsonArray ScheduleSchemeDialog::formattingValue() const
{
    QJsonArray out;
    QHash<QString, int> index;
    for (int row = 0; row < m_formatRules->rowCount(); ++row) {
        const QTableWidgetItem* first = m_formatRules->item(row, 0);
        if (!first)
            continue;
        const QJsonObject wrapper = first->data(Qt::UserRole).toJsonObject();
        const QJsonObject field = wrapper.value("field").toObject();
        const QJsonObject rule = wrapper.value("rule").toObject();
        const QString key = fieldKey(field);
        int at = index.value(key, -1);
        if (at < 0) {
            QJsonObject group;
            group["field"] = field;
            group["rules"] = QJsonArray{rule};
            out.append(group);
            index[key] = out.size() - 1;
        } else {
            QJsonObject group = out[at].toObject();
            QJsonArray rules = group.value("rules").toArray();
            rules.append(rule);
            group["rules"] = rules;
            out[at] = group;
        }
    }
    return out;
}

void ScheduleSchemeDialog::refreshPreview()
{
    if (m_preview == nullptr)
        return;
    const QJsonObject r = bridge("preview_schedule",
        {QString::fromUtf8(QJsonDocument(scheme()).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        m_preview->setRowCount(0);
        m_preview->setColumnCount(0);
        return;
    }
    const QJsonArray columns = r.value("columns").toArray();
    m_preview->setColumnCount(columns.size());
    QStringList headers;
    for (const QJsonValue& v : columns)
        headers << v.toObject().value("label").toString();
    m_preview->setHorizontalHeaderLabels(headers);
    const QJsonArray rows = r.value("rows").toArray();
    m_preview->setRowCount(rows.size());
    for (int i = 0; i < rows.size(); ++i) {
        const QJsonArray values = rows.at(i).toArray();
        for (int j = 0; j < values.size(); ++j)
            m_preview->setItem(i, j, new QTableWidgetItem(values.at(j).toString()));
    }
}

QJsonObject ScheduleSchemeDialog::scheme() const
{
    QJsonObject s;
    s["name"] = m_name->text().trimmed();
    QJsonArray classes;
    for (int i = 0; i < m_classes->count(); ++i)
        if (m_classes->item(i)->checkState() == Qt::Checked)
            classes << m_classes->item(i)->data(Qt::UserRole).toString();
    s["classes"] = classes;
    QJsonArray fields;
    QJsonArray group;
    for (int i = 0; i < m_fields->count(); ++i) {
        const QListWidgetItem* item = m_fields->item(i);
        QJsonObject f = item->data(Qt::UserRole).toJsonObject();
        // A renamed column keeps its new label; one left as shown keeps the built-in (translated) label.
        if (item->text() != item->data(ShownRole).toString() && !item->text().trimmed().isEmpty())
            f["label"] = item->text().trimmed();
        fields << f;
        if (item->checkState() == Qt::Checked)
            group << fieldKey(f);
    }
    s["fields"] = fields;
    s["group_by"] = group;
    s["unit"] = m_unit ? m_unit->currentData().toString() : QStringLiteral("m");
    if (m_minOpeningArea && m_minOpeningArea->value() > 0.0)
        s["min_opening_area"] = m_minOpeningArea->value();
    if (m_filterRules && m_filterRules->rowCount() > 0) {
        QJsonArray rules;
        for (int row = 0; row < m_filterRules->rowCount(); ++row)
            rules.append(m_filterRules->item(row, 0)->data(Qt::UserRole).toJsonObject());
        QJsonObject filters;
        filters["op"] = m_filterOp->currentData().toString();
        filters["rules"] = rules;
        s["filters"] = filters;
    }
    if (m_sortKeys && m_sortKeys->rowCount() > 0) {
        QJsonArray sort;
        for (int row = 0; row < m_sortKeys->rowCount(); ++row)
            sort.append(m_sortKeys->item(row, 0)->data(Qt::UserRole).toJsonObject());
        s["sort"] = sort;
    }
    if (m_groupHeaders && (m_groupHeaders->isChecked() || m_groupFooters->isChecked() || m_groupTotals->isChecked())) {
        QJsonObject grouping;
        grouping["headers"] = m_groupHeaders->isChecked();
        grouping["footers"] = m_groupFooters->isChecked();
        grouping["totals"] = m_groupTotals->isChecked();
        s["grouping"] = grouping;
    }
    const QJsonArray formatting = formattingValue();
    if (!formatting.isEmpty())
        s["formatting"] = formatting;
    if (m_embedded && !m_embedded->currentData().toString().isEmpty())
        s["embedded"] = m_embedded->currentData().toString();
    return s;
}

} // namespace kimbim
