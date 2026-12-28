// SPDX-License-Identifier: GPL-3.0-or-later
#include "PropertiesPanel.h"

#include <QComboBox>
#include <QCoreApplication>
#include <QHBoxLayout>
#include <QHash>
#include <QHeaderView>
#include <QJsonArray>
#include <QLocale>
#include <QMenu>
#include <QPalette>
#include <QPushButton>
#include <QRegularExpression>
#include <QTreeWidget>
#include <QTreeWidgetItemIterator>
#include <QVBoxLayout>

#include "ModelTreePanel.h"
#include "Units.h"

namespace kimbim {

QStringList renovationKeys()
{
    return {QStringLiteral("existing"), QStringLiteral("demolish"), QStringLiteral("new"),
            QStringLiteral("temporary"), QStringLiteral("auxiliary")};
}

QString renovationLabel(const QString& key)
{
    if (key == QLatin1String("existing"))
        return QCoreApplication::translate("Renovation", "Existing");
    if (key == QLatin1String("demolish"))
        return QCoreApplication::translate("Renovation", "To be demolished");
    if (key == QLatin1String("temporary"))
        return QCoreApplication::translate("Renovation", "Temporary");
    if (key == QLatin1String("auxiliary"))
        return QCoreApplication::translate("Renovation", "Auxiliary");
    return QCoreApplication::translate("Renovation", "New");
}

namespace {

enum Role { PsetRole = Qt::UserRole, PropRole, KindRole, SourceRole };
enum Kind { Text = 0, Number = 1, Bool = 2, ReadOnly = 3, NameKind = 4, Length = 5 };

constexpr const char* CONTEXT = "kimbim::PropertiesPanel";

// D391: the groups the app makes itself, in the order shown. They edit through their own operations.
const QStringList kOwnGroups{QStringLiteral("Dimensions"), QStringLiteral("Parameters"), QStringLiteral("Section"),
    QStringLiteral("Geometry"), QStringLiteral("Surfaces")};

// "IsExternal" -> "Is external", "DuctSegment" -> "Duct segment"; anything else stays as it is.
QString spaced(const QString& name)
{
    static const QRegularExpression camel(QStringLiteral("^[A-Z][A-Za-z0-9]*[a-z0-9][A-Z][A-Za-z0-9]*$"));
    if (!camel.match(name).hasMatch())
        return name;
    QString out;
    for (int i = 0; i < name.size(); ++i) {
        const bool starts = i > 0 && name[i].isUpper() && !name[i - 1].isUpper();
        const bool acronym = i + 1 >= name.size() || name[i + 1].isUpper();
        if (starts)
            out += QLatin1Char(' ');
        out += starts && !acronym ? name[i].toLower() : name[i];
    }
    return out;
}

// The name people read for a group or a property the app knows.
QString labelOf(const QString& name)
{
    static const QHash<QString, const char*> known{
        {QStringLiteral("Dimensions"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Dimensions")},
        {QStringLiteral("Parameters"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Parameters")},
        {QStringLiteral("Section"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Section")},
        {QStringLiteral("Geometry"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Geometry")},
        {QStringLiteral("Surfaces"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Surfaces")},
        {QStringLiteral("Length"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Length")},
        {QStringLiteral("Width"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Width")},
        {QStringLiteral("Height"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Height")},
        {QStringLiteral("Thickness"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Thickness")},
        {QStringLiteral("Sill height"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Sill height")},
        {QStringLiteral("Tread"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Tread")},
        {QStringLiteral("Riser (target)"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Riser (target)")},
        {QStringLiteral("Landing depth"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Landing depth")},
        {QStringLiteral("Flight split"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Flight split")},
        {QStringLiteral("Well width"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Well width")},
        {QStringLiteral("Slope %"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Slope %")},
        {QStringLiteral("Reference"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Reference")},
        {QStringLiteral("Status"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Status")},
        {QStringLiteral("IsExternal"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "External")},
        {QStringLiteral("LoadBearing"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Load bearing")},
        {QStringLiteral("FireRating"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Fire rating")},
        {QStringLiteral("AcousticRating"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Acoustic rating")},
        {QStringLiteral("ThermalTransmittance"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Thermal transmittance (U)")},
        {QStringLiteral("Combustible"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Combustible")},
        {QStringLiteral("SurfaceSpreadOfFlame"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Surface spread of flame")},
        {QStringLiteral("ExtendToStructure"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Extends to structure")},
        {QStringLiteral("Compartmentation"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Compartmentation")},
        {QStringLiteral("PitchAngle"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Pitch angle")},
        {QStringLiteral("HandicapAccessible"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Accessible")},
        {QStringLiteral("FireExit"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Fire exit")},
        {QStringLiteral("SelfClosing"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Self closing")},
        {QStringLiteral("SmokeStop"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Smoke stop")},
        {QStringLiteral("GlazingAreaFraction"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Glazing area fraction")},
        {QStringLiteral("PubliclyAccessible"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Publicly accessible")}};
    const auto it = known.constFind(name);
    return it != known.constEnd() ? QCoreApplication::translate(CONTEXT, *it) : spaced(name);
}

QString quantityLabel(const QString& key)
{
    static const QHash<QString, const char*> known{
        {QStringLiteral("length"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Length")},
        {QStringLiteral("height"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Height")},
        {QStringLiteral("thickness"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Thickness")},
        {QStringLiteral("perimeter"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Perimeter")},
        {QStringLiteral("area"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Area")},
        {QStringLiteral("gross_area"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Gross area")},
        {QStringLiteral("net_side_area"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Area")},
        {QStringLiteral("gross_side_area"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Gross area")},
        {QStringLiteral("opening_area"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Openings")},
        {QStringLiteral("section_area"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Section area")},
        {QStringLiteral("surface_area"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Surface area")},
        {QStringLiteral("volume"), QT_TRANSLATE_NOOP("kimbim::PropertiesPanel", "Volume")}};
    const auto it = known.constFind(key);
    return it != known.constEnd() ? QCoreApplication::translate(CONTEXT, *it) : key;
}

QString measureText(const QString& kind, double value)
{
    return kind == QLatin1String("area") ? units::areaText(value)
        : kind == QLatin1String("volume") ? units::volumeText(value)
                                          : units::lengthText(value);
}

// The app's own lengths (Dimensions, a library object's Parameters) are in metres: shown and typed in the
// project's unit. An IFC property set's lengths are in the file's unit and stay as they are.
bool isLength(const QJsonObject& p)
{
    const QString source = p.value("source").toString();
    return p.value("ifc_type").toString() == QLatin1String("IfcLengthMeasure") && p.value("value").isDouble()
        && (source == QLatin1String("dimension") || source == QLatin1String("parameter"));
}

QString valueText(const QJsonValue& v)
{
    switch (v.type()) {
    case QJsonValue::Double:
        return QLocale().toString(v.toDouble(), 'g', 12);
    case QJsonValue::String:
        return v.toString();
    case QJsonValue::Array: {
        QStringList parts;
        for (const auto& x : v.toArray())
            parts << valueText(x);
        return QStringLiteral("(%1)").arg(parts.join(QStringLiteral(", ")));
    }
    case QJsonValue::Null:
        return QStringLiteral("—");
    case QJsonValue::Bool: // a read-only on/off (D100: a library object's summary)
        return v.toBool() ? QCoreApplication::translate("kimbim::PropertiesPanel", "Yes")
                          : QCoreApplication::translate("kimbim::PropertiesPanel", "No");
    default:
        return {};
    }
}

Kind kindOf(const QJsonObject& p)
{
    if (!p.value("editable").toBool())
        return ReadOnly;
    const QJsonValue v = p.value("value");
    const QString t = p.value("ifc_type").toString();
    if (v.isBool() || t == QLatin1String("IfcBoolean") || t == QLatin1String("IfcLogical"))
        return Bool;
    if (p.value("ifc_type").toString() == QLatin1String("IfcLengthMeasure")
        && p.value("source").toString() == QLatin1String("dimension"))
        return Length;
    if (v.isDouble())
        return Number;
    return Text;
}

} // namespace

PropertiesPanel::PropertiesPanel(QWidget* parent)
    : QWidget(parent)
    , m_tree(new QTreeWidget(this))
{
    m_tree->setColumnCount(2);
    m_tree->setHeaderLabels({tr("Property"), tr("Value")});
    // Long Revit pset/type names must not push the Value column off screen: fixed, resizable widths.
    m_tree->header()->setSectionResizeMode(0, QHeaderView::Interactive);
    m_tree->header()->setStretchLastSection(true);
    m_tree->setColumnWidth(0, 170);
    m_tree->setTextElideMode(Qt::ElideMiddle);
    m_tree->setIndentation(12);
    m_tree->setUniformRowHeights(true);
    m_tree->setEditTriggers(QAbstractItemView::DoubleClicked | QAbstractItemView::EditKeyPressed
        | QAbstractItemView::SelectedClicked);
    m_tree->setContextMenuPolicy(Qt::CustomContextMenu);
    auto* layout = new QVBoxLayout(this);
    layout->setContentsMargins(0, 0, 0, 0);
    layout->addWidget(m_tree);
    connect(m_tree, &QTreeWidget::itemChanged, this, &PropertiesPanel::onItemChanged);
    connect(m_tree, &QTreeWidget::customContextMenuRequested, this, &PropertiesPanel::showContextMenu);
    const auto remember = [this](bool open) {
        return [this, open](const QTreeWidgetItem* item) {
            if (!m_building && item->data(0, SourceRole).toString() == QLatin1String("ifc"))
                m_ifcDataOpen = open;
        };
    };
    connect(m_tree, &QTreeWidget::itemExpanded, this, remember(true));
    connect(m_tree, &QTreeWidget::itemCollapsed, this, remember(false));
}

void PropertiesPanel::clear()
{
    m_building = true;
    m_tree->clear(); // deletes the status drop-down (an item widget) too
    m_name = nullptr;
    m_status = nullptr;
    m_material = nullptr;
    m_building = false;
}

void PropertiesPanel::showError(const QString& message)
{
    clear();
    m_building = true;
    new QTreeWidgetItem(m_tree, {tr("Error"), message});
    m_building = false;
}

void PropertiesPanel::showMulti(const QJsonObject& merged)
{
    if (merged.contains("error")) {
        showError(merged.value("error").toString());
        return;
    }
    clear();
    m_building = true;
    const int count = merged.value("count").toInt();
    QStringList types;
    QStringList classes;
    for (const auto& t : merged.value("types").toArray()) {
        classes << t.toString();
        types << spaced(ModelTreePanel::plainName(t.toString()));
    }
    types.removeDuplicates();
    auto* element = new QTreeWidgetItem(m_tree,
        {count > 1 ? tr("%n element(s)", nullptr, count) : tr("Element"), types.join(QStringLiteral(", "))});
    element->setToolTip(1, classes.join(QStringLiteral(", ")));
    const QJsonObject name = merged.value("name").toObject();
    m_name = new QTreeWidgetItem(element, {tr("Name"), QString()});
    m_name->setData(1, KindRole, NameKind);
    m_name->setFlags(m_name->flags() | Qt::ItemIsEditable);
    if (name.value("varies").toBool()) {
        m_name->setText(1, variesText());
        QFont italic = m_name->font(1);
        italic.setItalic(true);
        m_name->setFont(1, italic);
    } else {
        m_name->setText(1, name.value("value").toString());
    }
    addSummary(element, merged);
    // D99: placed objects whose library definition changed since they were placed.
    if (const int outdated = merged.value("library_update").toInt(); outdated > 0) {
        auto* row = new QTreeWidgetItem(element, {tr("Library"), QString()});
        row->setFlags(row->flags() & ~Qt::ItemIsEditable);
        auto* button = new QPushButton(tr("Update from library (%n)", nullptr, outdated), m_tree);
        button->setObjectName(QStringLiteral("libraryUpdate"));
        button->setToolTip(tr("The library has a newer version of this object; values that still exist are kept"));
        connect(button, &QPushButton::clicked, this, &PropertiesPanel::updateFromLibraryRequested);
        m_tree->setItemWidget(row, 1, button);
    }
    // D74: the renovation status (not for annotations, which have none).
    const QJsonObject status = merged.value("status").toObject();
    if (status.value("varies").toBool() || status.value("value").isString()) {
        auto* item = new QTreeWidgetItem(element, {tr("Renovation status"), QString()});
        m_status = new QComboBox(m_tree);
        m_status->setObjectName(QStringLiteral("renovationStatus"));
        if (status.value("varies").toBool())
            m_status->addItem(variesText(), QString());
        for (const QString& k : renovationKeys())
            m_status->addItem(renovationLabel(k), k);
        m_status->setCurrentIndex(std::max(0, m_status->findData(status.value("value").toString())));
        connect(m_status, &QComboBox::currentIndexChanged, this, [this](int i) {
            const QString key = m_status ? m_status->itemData(i).toString() : QString();
            if (!m_building && !key.isEmpty())
                emit statusEdited(key);
        });
        m_tree->setItemWidget(item, 1, m_status);
    }
    // D96: the element's composite (walls, slabs) or building material, changed from a list.
    const QJsonObject material = merged.value("material").toObject();
    if (!material.isEmpty()) {
        const QString kind = material.value("kind").toString();
        auto* item = new QTreeWidgetItem(element, {kind == QLatin1String("composite") ? tr("Composite") : tr("Building material"), QString()});
        m_material = new QComboBox(m_tree);
        m_material->setObjectName(QStringLiteral("elementMaterial"));
        if (material.value("varies").toBool())
            m_material->addItem(variesText(), QString());
        else if (material.value("value").toString().isEmpty())
            m_material->addItem(tr("(none)"), QString());
        for (const auto& c : material.value("choices").toArray())
            m_material->addItem(c.toString(), c.toString());
        m_material->setCurrentIndex(std::max(0, m_material->findData(material.value("value").toString())));
        m_material->setEnabled(material.value("editable").toBool());
        if (!m_material->isEnabled())
            m_material->setToolTip(tr("Set by the element's profile or layers: edit them in Graphics > Composites"));
        connect(m_material, &QComboBox::currentIndexChanged, this, [this, kind](int i) {
            const QString name = m_material ? m_material->itemData(i).toString() : QString();
            if (!m_building && !name.isEmpty())
                emit materialEdited(kind, name);
        });
        m_tree->setItemWidget(item, 1, m_material);
    }
    // M2: the classification references assigned to the selection.
    const QJsonArray classifications = merged.value("classifications").toArray();
    if (!classifications.isEmpty()) {
        auto* group = new QTreeWidgetItem(element, {tr("Classifications"), QString()});
        group->setData(0, SourceRole, QStringLiteral("classification"));
        for (const auto& value : classifications) {
            const QJsonObject c = value.toObject();
            new QTreeWidgetItem(group, {c.value("system").toString(),
                QStringLiteral("%1  %2").arg(c.value("identification").toString(), c.value("name").toString())});
        }
        group->setExpanded(true);
    }
    element->setExpanded(true);

    // D391: the app's own groups, then the common property sets, then every other one under "IFC data".
    const QJsonObject psets = merged.value("psets").toObject();
    const QJsonArray quantities = merged.value("quantities").toArray();
    for (const QString& own : kOwnGroups) {
        if (psets.contains(own))
            addPset(nullptr, own, psets.value(own).toObject(), merged);
        else if (own == QLatin1String("Dimensions") && !quantities.isEmpty())
            addPset(nullptr, own, {}, merged);
        if (own == QLatin1String("Dimensions") && !quantities.isEmpty())
            addQuantities(m_tree->topLevelItem(m_tree->topLevelItemCount() - 1), quantities);
    }
    static const QRegularExpression common(QStringLiteral("^Pset_\\w+Common$"));
    for (auto p = psets.begin(); p != psets.end(); ++p)
        if (common.match(p.key()).hasMatch())
            addPset(nullptr, p.key(), p.value().toObject(), merged);
    auto* data = new QTreeWidgetItem(m_tree, {tr("IFC data"), QString()});
    data->setData(0, SourceRole, QStringLiteral("ifc"));
    if (count == 1 && !merged.value("guids").toArray().isEmpty())
        new QTreeWidgetItem(data, {QStringLiteral("GlobalId"), merged.value("guids").toArray().first().toString()});
    for (auto p = psets.begin(); p != psets.end(); ++p)
        if (!kOwnGroups.contains(p.key()) && !common.match(p.key()).hasMatch())
            addPset(data, p.key(), p.value().toObject(), merged);
    data->setExpanded(m_ifcDataOpen);
    data->setHidden(data->childCount() == 0);
    m_building = false;
}

// The rows the user looks for first: the type and the level.
void PropertiesPanel::addSummary(QTreeWidgetItem* element, const QJsonObject& merged)
{
    const auto add = [&](const char* key, const QString& label) {
        const QJsonObject v = merged.value(QLatin1String(key)).toObject();
        const bool varies = v.value("varies").toBool();
        if (!varies && v.value("value").toString().isEmpty())
            return;
        auto* row = new QTreeWidgetItem(element, {label, varies ? variesText() : v.value("value").toString()});
        if (varies) {
            QFont italic = row->font(1);
            italic.setItalic(true);
            row->setFont(1, italic);
        }
    };
    add("type_name", tr("Type"));
    add("level", tr("Level"));
}

void PropertiesPanel::addQuantities(QTreeWidgetItem* group, const QJsonArray& quantities)
{
    for (const auto& value : quantities) {
        const QJsonObject q = value.toObject();
        const QString label = quantityLabel(q.value("key").toString());
        const bool varies = q.value("varies").toBool();
        auto* row = new QTreeWidgetItem(group, {q.value("total").toBool() ? tr("%1 (total)").arg(label) : label,
            varies ? variesText() : measureText(q.value("kind").toString(), q.value("value").toDouble())});
        row->setData(0, PsetRole, QStringLiteral("Quantities"));
        row->setData(0, PropRole, q.value("key").toString());
        row->setData(0, SourceRole, QStringLiteral("quantity"));
        row->setData(1, KindRole, ReadOnly);
        if (varies) {
            QFont italic = row->font(1);
            italic.setItalic(true);
            row->setFont(1, italic);
        }
    }
}

void PropertiesPanel::addPset(QTreeWidgetItem* parent, const QString& name, const QJsonObject& props, const QJsonObject& merged)
{
    static const QRegularExpression common(QStringLiteral("^Pset_\\w+Common$"));
    const bool own = kOwnGroups.contains(name);
    const bool readable = own || common.match(name).hasMatch(); // the raw data keeps its IFC names
    auto* group = parent ? new QTreeWidgetItem(parent) : new QTreeWidgetItem(m_tree);
    group->setText(0, own ? labelOf(name) : readable ? tr("Common properties") : name);
    if (!own)
        group->setToolTip(0, name);
    group->setData(0, PsetRole, name);
    for (auto v = props.begin(); v != props.end(); ++v) {
        const QJsonObject prop = v.value().toObject();
        const Kind kind = kindOf(prop);
        auto* item = new QTreeWidgetItem(group, {readable ? labelOf(v.key()) : v.key(), QString()});
        if (readable && !own)
            item->setToolTip(0, QStringLiteral("%1.%2").arg(name, v.key()));
        item->setData(0, PsetRole, name);
        item->setData(0, PropRole, v.key());
        item->setData(1, KindRole, kind);
        item->setToolTip(1, prop.value("source").toString() == QLatin1String("dimension")
                ? (kind == ReadOnly ? QString() : tr("Editing it changes the element"))
                : prop.value("ifc_type").toString());
        const bool varies = prop.value("varies").toBool();
        // D97: a value picked from a list (reference line, surfaces): a drop-down in the cell.
        if (kind != ReadOnly && prop.value("choices").isArray()) {
            auto* combo = new QComboBox(m_tree);
            combo->setObjectName(QStringLiteral("choice:%1/%2").arg(name, v.key()));
            if (varies)
                combo->addItem(variesText(), QString());
            for (const auto& c : prop.value("choices").toArray())
                combo->addItem(c.toString(), c.toString());
            combo->setCurrentIndex(std::max(0, combo->findData(prop.value("value").toString())));
            const QString pset = name, key = v.key();
            connect(combo, &QComboBox::currentIndexChanged, this, [this, combo, pset, key](int i) {
                const QString value = combo->itemData(i).toString();
                if (!m_building && !value.isEmpty())
                    emit propertyEdited(pset, key, QJsonValue(value));
            });
            item->setFlags(item->flags() & ~Qt::ItemIsEditable);
            m_tree->setItemWidget(item, 1, combo);
            continue;
        }
        if (kind == Bool) {
            item->setFlags((item->flags() | Qt::ItemIsUserCheckable) & ~Qt::ItemIsEditable);
            item->setCheckState(1, varies ? Qt::PartiallyChecked
                                          : (prop.value("value").toBool() ? Qt::Checked : Qt::Unchecked));
        } else {
            if (kind != ReadOnly)
                item->setFlags(item->flags() | Qt::ItemIsEditable);
            else
                item->setFlags(item->flags() & ~Qt::ItemIsEditable);
            item->setText(1, varies ? variesText()
                : isLength(prop) ? units::lengthText(prop.value("value").toDouble()) : valueText(prop.value("value")));
        }
        if (varies) {
            QFont italic = item->font(1);
            italic.setItalic(true);
            item->setFont(1, italic);
        }
        // D50: where the value comes from. Inherited values are dimmed; overrides name the type value.
        const QString source = prop.value("source").toString();
        item->setData(0, SourceRole, source);
        const QString ifcType = prop.value("ifc_type").toString();
        if (source == QLatin1String("type")) {
            const QBrush dim = palette().brush(QPalette::Disabled, QPalette::Text);
            item->setForeground(0, dim);
            item->setForeground(1, dim);
            item->setToolTip(1, QStringLiteral("%1\n%2").arg(fromTypeText(), ifcType));
        } else if (source == QLatin1String("override")) {
            item->setToolTip(1, QStringLiteral("%1\n%2")
                                    .arg(tr("Overrides the type value: %1").arg(valueText(prop.value("type_value"))), ifcType));
        } else if (source == QLatin1String("mixed")) {
            item->setToolTip(1, QStringLiteral("%1\n%2").arg(tr("Some selected elements use their type's value"), ifcType));
        } else {
            item->setForeground(1, palette().brush(QPalette::Active, QPalette::Text));
        }
    }
    // D100: a library object's Parameters are a summary; Edit... opens the Object settings dialog
    // (off when the selection holds more than one type).
    if (name == QLatin1String("Parameters") && merged.contains("object_settings")) {
        group->setData(0, SourceRole, QStringLiteral("parameter")); // no pset: nothing to add to it
        for (int i = 1; i < group->childCount(); ++i) // the type first (JSON objects come sorted)
            if (group->child(i)->data(0, PropRole).toString() == QLatin1String("Type"))
                group->insertChild(0, group->takeChild(i));
        auto* row = new QTreeWidgetItem(group, {QString(), QString()});
        row->setFlags(row->flags() & ~Qt::ItemIsEditable);
        auto* buttons = new QWidget(m_tree);
        auto* layout = new QHBoxLayout(buttons);
        layout->setContentsMargins(0, 0, 0, 0);
        auto* button = new QPushButton(tr("Edit..."), buttons);
        button->setObjectName(QStringLiteral("objectSettingsEdit"));
        const bool enabled = merged.value("object_settings").toObject().value("enabled").toBool();
        button->setEnabled(enabled);
        button->setToolTip(enabled ? tr("Change these objects' settings, or move them to another saved version")
                                   : tr("The selection holds objects of more than one type"));
        connect(button, &QPushButton::clicked, this, &PropertiesPanel::objectSettingsRequested);
        // D101: the Object Editor on a copy of the selection's type (its values as the defaults)
        auto* copy = new QPushButton(tr("Customise a copy..."), buttons);
        copy->setObjectName(QStringLiteral("objectCustomiseCopy"));
        copy->setEnabled(enabled);
        copy->setToolTip(enabled ? tr("A new library object made from this one in the Object Editor")
                                 : tr("The selection holds objects of more than one type"));
        connect(copy, &QPushButton::clicked, this, &PropertiesPanel::customiseCopyRequested);
        layout->addWidget(button);
        layout->addWidget(copy);
        layout->addStretch();
        m_tree->setItemWidget(row, 1, buttons);
    }
    group->setExpanded(true);
}

QTreeWidgetItem* PropertiesPanel::itemFor(const QString& pset, const QString& prop) const
{
    for (QTreeWidgetItemIterator it(m_tree); *it; ++it)
        if ((*it)->data(0, PsetRole).toString() == pset && (*it)->data(0, PropRole).toString() == prop)
            return *it;
    return nullptr;
}

void PropertiesPanel::onItemChanged(QTreeWidgetItem* item, int column)
{
    if (m_building || column != 1)
        return;
    const int kind = item->data(1, KindRole).toInt();
    if (kind == NameKind) {
        if (item->text(1) != variesText())
            emit nameEdited(item->text(1));
        return;
    }
    const QString pset = item->data(0, PsetRole).toString();
    const QString prop = item->data(0, PropRole).toString();
    if (pset.isEmpty() || prop.isEmpty() || kind == ReadOnly)
        return;
    if (kind == Bool) {
        if (item->checkState(1) != Qt::PartiallyChecked)
            emit propertyEdited(pset, prop, QJsonValue(item->checkState(1) == Qt::Checked));
        return;
    }
    const QString text = item->text(1);
    if (text == variesText())
        return;
    if (kind == Length) { // typed in the project's unit, with its own unit, or a sum ("3.6/2", "12'")
        const double metres = units::metresPer(units::projectUnit());
        if (const std::optional<double> v = units::evaluate(units::withoutGroups(text), metres)) {
            emit propertyEdited(pset, prop, QJsonValue(*v * metres));
            return;
        }
    }
    if (kind == Number) {
        bool ok = false;
        const double d = QLocale().toDouble(text, &ok);
        const double c = ok ? d : QLocale::c().toDouble(text, &ok);
        if (ok) {
            emit propertyEdited(pset, prop, QJsonValue(c));
            return;
        }
    }
    emit propertyEdited(pset, prop, QJsonValue(text)); // the bridge converts to the property's IFC type
}

QList<QAction*> PropertiesPanel::actionsFor(QTreeWidgetItem* item, QObject* parent)
{
    if (!parent)
        parent = this;
    QList<QAction*> out;
    auto add = [&](const char* name, const QString& text, auto slot) {
        auto* a = new QAction(text, parent);
        a->setObjectName(QLatin1String(name));
        connect(a, &QAction::triggered, this, slot);
        out << a;
    };
    const QString pset = item ? item->data(0, PsetRole).toString() : QString();
    const QString prop = item ? item->data(0, PropRole).toString() : QString();
    const QString source = item ? item->data(0, SourceRole).toString() : QString();
    const bool editable = item && item->data(1, KindRole).toInt() != ReadOnly;
    const bool fromType = source == QLatin1String("type") || source == QLatin1String("override")
        || source == QLatin1String("mixed");
    if (!prop.isEmpty() && editable && fromType)
        add("editTypeValue", tr("Edit type value..."), [this, pset, prop] { emit typeEditRequested(pset, prop); });
    if (!prop.isEmpty() && (source == QLatin1String("override") || source == QLatin1String("mixed")))
        add("resetToType", tr("Reset to type value"), [this, pset, prop] { emit resetToTypeRequested(pset, prop); });
    // Measured dimensions and a library object's Parameters summary (D100) are no property set: no
    // property to add or remove.
    const bool dimension = source == QLatin1String("dimension") || source == QLatin1String("parameter")
        || source == QLatin1String("quantity")
        || pset == QLatin1String("Dimensions");
    if (!pset.isEmpty() && !dimension)
        add("addProperty", tr("Add property to %1...").arg(pset), [this, pset] { emit addPropertyRequested(pset); });
    if (!prop.isEmpty() && editable && !dimension && source != QLatin1String("type")) // inherited values have nothing to remove
        add("removeProperty", tr("Remove property %1").arg(prop), [this, pset, prop] { emit propertyRemoved(pset, prop); });
    if (m_name)
        add("addPropertySet", tr("Add property set..."), [this] { emit addPropertySetRequested(); });
    return out;
}

void PropertiesPanel::showContextMenu(const QPoint& pos)
{
    QMenu menu(this);
    menu.addActions(actionsFor(m_tree->itemAt(pos), &menu));
    if (!menu.isEmpty())
        menu.exec(m_tree->viewport()->mapToGlobal(pos));
}

} // namespace kimbim
