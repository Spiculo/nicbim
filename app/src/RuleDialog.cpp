// SPDX-License-Identifier: GPL-3.0-or-later
#include "RuleDialog.h"

#include "SchedulesDialog.h"

#include <QComboBox>
#include <QDialogButtonBox>
#include <QFormLayout>
#include <QHBoxLayout>
#include <QHash>
#include <QLabel>
#include <QLineEdit>
#include <QLocale>
#include <QPushButton>
#include <QSignalBlocker>
#include <QSpinBox>
#include <QToolButton>
#include <QVBoxLayout>

namespace kimbim {

namespace {

bool isNumber(const QString& kind)
{
    return kind == QLatin1String("length") || kind == QLatin1String("area") || kind == QLatin1String("volume")
        || kind == QLatin1String("percent") || kind == QLatin1String("count") || kind == QLatin1String("number");
}

QString unitOf(const QString& kind)
{
    if (kind == QLatin1String("length"))
        return QStringLiteral("m");
    if (kind == QLatin1String("area"))
        return QStringLiteral("m²");
    if (kind == QLatin1String("volume"))
        return QStringLiteral("m³");
    return kind == QLatin1String("percent") ? QStringLiteral("%") : QString();
}

QString opText(const QString& op)
{
    static const QHash<QString, QString> texts = {
        {QStringLiteral("gte"), RuleDialog::tr("at least")}, {QStringLiteral("lte"), RuleDialog::tr("at most")},
        {QStringLiteral("gt"), RuleDialog::tr("more than")}, {QStringLiteral("lt"), RuleDialog::tr("less than")},
        {QStringLiteral("eq"), RuleDialog::tr("equal to")}, {QStringLiteral("ne"), RuleDialog::tr("not equal to")},
        {QStringLiteral("contains"), RuleDialog::tr("contains")},
        {QStringLiteral("not_contains"), RuleDialog::tr("does not contain")},
        {QStringLiteral("is_not_empty"), RuleDialog::tr("has a value")},
        {QStringLiteral("is_empty"), RuleDialog::tr("has no value")}};
    return texts.value(op, op);
}

bool takesNoValue(const QString& op)
{
    return op == QLatin1String("is_empty") || op == QLatin1String("is_not_empty");
}

QString valueText(const QJsonValue& v)
{
    if (v.isDouble())
        return QLocale().toString(v.toDouble(), 'g', 10).remove(QLocale().groupSeparator());
    return v.isBool() ? (v.toBool() ? QStringLiteral("true") : QStringLiteral("false")) : v.toString();
}

// "2.5" and "2,5" in any language.
bool numberOf(const QString& text, double* out)
{
    bool ok = false;
    *out = QString(text).trimmed().replace(QLatin1Char(','), QLatin1Char('.')).toDouble(&ok);
    return ok;
}

QString fieldText(const QJsonObject& field, const QJsonArray& fields)
{
    for (const auto& f : fields)
        if (f.toObject().value("field").toObject() == field)
            return RuleDialog::labelText(f.toObject().value("label").toString());
    const QString pset = field.value("pset").toString(), name = field.value("name").toString();
    return pset.isEmpty() ? name : pset + QLatin1Char('.') + name;
}

QString kindOf(const QJsonObject& field, const QJsonArray& fields)
{
    for (const auto& f : fields)
        if (f.toObject().value("field").toObject() == field)
            return f.toObject().value("kind").toString();
    return {};
}

QString perText(const QString& per)
{
    if (per == QLatin1String("dwelling"))
        return RuleDialog::tr("in each dwelling");
    return per == QLatin1String("level") ? RuleDialog::tr("on each level") : RuleDialog::tr("in the building");
}

QString countText(const QString& op)
{
    if (op == QLatin1String("gte"))
        return RuleDialog::tr("At least");
    if (op == QLatin1String("lte"))
        return RuleDialog::tr("At most");
    return op == QLatin1String("eq") ? RuleDialog::tr("Exactly") : RuleDialog::tr("All of them");
}

QJsonArray fieldsOf(const QJsonValue& subject, const QJsonArray& subjects)
{
    const QString key = subject.isString() ? subject.toString() : QStringLiteral("other");
    for (const auto& s : subjects)
        if (s.toObject().value("key").toString() == key)
            return s.toObject().value("fields").toArray();
    return {};
}

} // namespace

// ---------------------------------------------------------------- a line

RuleLine::RuleLine(QWidget* parent)
    : QWidget(parent)
    , m_field(new QComboBox(this))
    , m_op(new QComboBox(this))
    , m_value(new QLineEdit(this))
    , m_unit(new QLabel(this))
{
    m_field->setObjectName(QStringLiteral("ruleField"));
    m_field->setEditable(true);
    m_field->setInsertPolicy(QComboBox::NoInsert);
    m_field->setMinimumContentsLength(24);
    m_field->lineEdit()->setPlaceholderText(tr("Property set.Property"));
    m_field->setToolTip(tr("Pick one, or type a property as Property set.Property"));
    m_op->setObjectName(QStringLiteral("ruleOp"));
    m_value->setObjectName(QStringLiteral("ruleValue"));
    m_value->setMaximumWidth(140);
    m_unit->setMinimumWidth(m_unit->fontMetrics().horizontalAdvance(QStringLiteral("m³ ")));
    auto* row = new QHBoxLayout(this);
    row->setContentsMargins(0, 0, 0, 0);
    row->addWidget(m_field, 1);
    row->addWidget(m_op);
    row->addWidget(m_value);
    row->addWidget(m_unit);
    connect(m_field, &QComboBox::currentTextChanged, this, &RuleLine::fieldChanged);
    connect(m_op, &QComboBox::currentIndexChanged, this, [this] {
        m_value->setEnabled(!takesNoValue(m_op->currentData().toString()));
        emit changed();
    });
    connect(m_value, &QLineEdit::textChanged, this, &RuleLine::changed);
    fieldChanged();
}

void RuleLine::setFields(const QJsonArray& fields)
{
    const QJsonObject was = field();
    {
        const QSignalBlocker block(m_field);
        m_field->clear();
        for (const auto& v : fields) {
            const QJsonObject f = v.toObject();
            m_field->addItem(RuleDialog::labelText(f.value("label").toString()), f);
        }
        int at = fields.isEmpty() ? -1 : 0;
        for (int i = 0; i < m_field->count(); ++i)
            if (m_field->itemData(i).toJsonObject().value("field").toObject() == was)
                at = i;
        m_field->setCurrentIndex(at);
        if (was.value("source").toString() == QLatin1String("property"))
            m_field->setEditText(fieldText(was, {}));
    }
    fieldChanged();
}

QJsonObject RuleLine::field() const
{
    const QString text = m_field->currentText().trimmed();
    const int at = m_field->findText(text, Qt::MatchFixedString); // typed or picked
    if (at >= 0)
        return m_field->itemData(at).toJsonObject().value("field").toObject();
    const auto dot = text.indexOf(QLatin1Char('.'));
    if (dot <= 0 || dot == text.size() - 1)
        return {};
    return {{"source", "property"}, {"pset", text.left(dot).trimmed()}, {"name", text.mid(dot + 1).trimmed()}};
}

void RuleLine::fieldChanged()
{
    const int at = m_field->findText(m_field->currentText().trimmed(), Qt::MatchFixedString);
    m_kind = at >= 0 ? m_field->itemData(at).toJsonObject().value("kind").toString() : QString();
    m_unit->setText(unitOf(m_kind));
    QStringList ops;
    if (isNumber(m_kind))
        ops = {QStringLiteral("gte"), QStringLiteral("lte"), QStringLiteral("gt"), QStringLiteral("lt"), QStringLiteral("eq"),
            QStringLiteral("ne")};
    else if (m_kind == QLatin1String("text"))
        ops = {QStringLiteral("contains"), QStringLiteral("not_contains"), QStringLiteral("eq"), QStringLiteral("ne"),
            QStringLiteral("is_not_empty"), QStringLiteral("is_empty")};
    else // a property can be anything
        ops = {QStringLiteral("is_not_empty"), QStringLiteral("eq"), QStringLiteral("ne"), QStringLiteral("gte"),
            QStringLiteral("lte"), QStringLiteral("gt"), QStringLiteral("lt"), QStringLiteral("contains"),
            QStringLiteral("not_contains"), QStringLiteral("is_empty")};
    const QString was = m_op->currentData().toString();
    {
        const QSignalBlocker block(m_op);
        m_op->clear();
        for (const QString& op : std::as_const(ops))
            m_op->addItem(opText(op), op);
        m_op->setCurrentIndex(std::max(0, m_op->findData(was)));
    }
    m_value->setEnabled(!takesNoValue(m_op->currentData().toString()));
    emit changed();
}

void RuleLine::setLine(const QJsonObject& line)
{
    const QJsonObject f = line.value("field").toObject();
    int at = -1;
    for (int i = 0; i < m_field->count(); ++i)
        if (m_field->itemData(i).toJsonObject().value("field").toObject() == f)
            at = i;
    if (at >= 0)
        m_field->setCurrentIndex(at);
    else
        m_field->setEditText(fieldText(f, {}));
    m_op->setCurrentIndex(std::max(0, m_op->findData(line.value("op").toString())));
    m_value->setText(valueText(line.value("value")));
}

QJsonObject RuleLine::line() const
{
    const QJsonObject f = field();
    const QString op = m_op->currentData().toString(), text = m_value->text().trimmed();
    if (f.isEmpty())
        return {};
    QJsonObject out{{"field", f}, {"op", op}};
    if (takesNoValue(op))
        return out;
    double number = 0;
    const bool isNum = numberOf(text, &number);
    const bool ordered = op == QLatin1String("gte") || op == QLatin1String("lte") || op == QLatin1String("gt") || op == QLatin1String("lt");
    if (text.isEmpty() || ((ordered || isNumber(m_kind)) && !isNum))
        return {};
    const bool asText = m_kind == QLatin1String("text") || op == QLatin1String("contains") || op == QLatin1String("not_contains");
    if (!asText && isNum)
        out.insert("value", number);
    else if (!asText && (text == QLatin1String("true") || text == QLatin1String("false")))
        out.insert("value", text == QLatin1String("true"));
    else
        out.insert("value", text);
    return out;
}

// ---------------------------------------------------------------- the dialog

RuleDialog::RuleDialog(const QJsonArray& subjects, const QStringList& classes, QWidget* parent)
    : QDialog(parent)
    , m_subjects(subjects)
    , m_name(new QLineEdit(this))
    , m_subject(new QComboBox(this))
    , m_conditions(new QVBoxLayout)
    , m_addCondition(new QPushButton(tr("Add condition"), this))
    , m_limit(new RuleLine(this))
    , m_countOp(new QComboBox(this))
    , m_count(new QSpinBox(this))
    , m_per(new QComboBox(this))
    , m_severity(new QComboBox(this))
    , m_reference(new QLineEdit(this))
    , m_set(new QLineEdit(this))
    , m_quote(new QLabel(this))
{
    setObjectName(QStringLiteral("ruleDialog"));
    setWindowTitle(tr("Rule"));
    m_name->setObjectName(QStringLiteral("ruleName"));
    m_subject->setObjectName(QStringLiteral("ruleSubject"));
    m_subject->setEditable(true); // an IFC class can be typed, several separated by commas
    m_subject->setInsertPolicy(QComboBox::NoInsert);
    for (const auto& s : subjects)
        if (const QString key = s.toObject().value("key").toString(); key != QLatin1String("other"))
            m_subject->addItem(subjectText(key), key);
    for (const QString& c : classes)
        m_subject->addItem(c);
    m_addCondition->setObjectName(QStringLiteral("ruleAddCondition"));
    m_addCondition->setAutoDefault(false);
    m_conditions->setContentsMargins(0, 0, 0, 0);
    m_countOp->setObjectName(QStringLiteral("ruleCountOp"));
    for (const char* op : {"", "gte", "lte", "eq"})
        m_countOp->addItem(countText(QLatin1String(op)), QString::fromLatin1(op));
    m_count->setObjectName(QStringLiteral("ruleCount"));
    m_count->setRange(0, 9999);
    m_count->setValue(1);
    m_per->setObjectName(QStringLiteral("rulePer"));
    m_severity->setObjectName(QStringLiteral("ruleSeverity"));
    m_severity->addItem(tr("Error"), QStringLiteral("error"));
    m_severity->addItem(tr("Warning"), QStringLiteral("warning"));
    m_reference->setObjectName(QStringLiteral("ruleReference"));
    m_set->setObjectName(QStringLiteral("ruleSet"));
    m_quote->setObjectName(QStringLiteral("ruleQuote"));
    m_quote->setTextFormat(Qt::PlainText);
    m_quote->setWordWrap(true);
    m_quote->setTextInteractionFlags(Qt::TextSelectableByMouse);
    m_quote->hide();

    auto* when = new QVBoxLayout;
    when->addLayout(m_conditions);
    when->addWidget(m_addCondition, 0, Qt::AlignLeft);
    auto* form = new QFormLayout;
    form->setFieldGrowthPolicy(QFormLayout::AllNonFixedFieldsGrow);
    form->addRow(tr("Name:"), m_name);
    form->addRow(tr("Elements:"), m_subject);
    form->addRow(tr("Only when:"), when);
    form->addRow(tr("Must have:"), m_limit);
    auto* howMany = new QHBoxLayout;
    howMany->addWidget(m_countOp);
    howMany->addWidget(m_count);
    howMany->addWidget(m_per);
    howMany->addStretch(1);
    form->addRow(tr("How many:"), howMany);
    form->addRow(tr("Severity:"), m_severity);
    form->addRow(tr("Regulation:"), m_set);
    form->addRow(tr("Article:"), m_reference);
    form->addRow(QString(), m_quote);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, this);
    m_ok = buttons->button(QDialogButtonBox::Ok);
    connect(buttons, &QDialogButtonBox::accepted, this, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
    auto* layout = new QVBoxLayout(this);
    layout->addLayout(form);
    layout->addStretch(1);
    layout->addWidget(buttons);
    connect(m_subject, &QComboBox::currentTextChanged, this, &RuleDialog::subjectChanged);
    connect(m_name, &QLineEdit::textChanged, this, &RuleDialog::validate);
    connect(m_limit, &RuleLine::changed, this, &RuleDialog::validate);
    connect(m_countOp, &QComboBox::currentIndexChanged, this, &RuleDialog::countChanged);
    connect(m_addCondition, &QPushButton::clicked, this, [this] {
        addCondition();
        validate();
    });
    resize(620, sizeHint().height());
    subjectChanged();
}

QString RuleDialog::subjectText(const QJsonValue& subject)
{
    static const QHash<QString, QString> texts = {
        {QStringLiteral("rooms"), tr("Rooms")}, {QStringLiteral("doors"), tr("Doors")}, {QStringLiteral("windows"), tr("Windows")},
        {QStringLiteral("stairs"), tr("Stairs")}, {QStringLiteral("ramps"), tr("Ramps")},
        {QStringLiteral("railings"), tr("Railings")}, {QStringLiteral("walls"), tr("Walls")},
        {QStringLiteral("slabs"), tr("Slabs")}, {QStringLiteral("columns"), tr("Columns")},
        {QStringLiteral("beams"), tr("Beams")}, {QStringLiteral("roofs"), tr("Roofs")},
        {QStringLiteral("building"), tr("Whole building")}};
    if (subject.isString())
        return texts.value(subject.toString(), subject.toString());
    QStringList classes;
    for (const auto& c : subject.toObject().value("classes").toArray())
        classes << c.toString();
    return classes.join(QStringLiteral(", "));
}

QString RuleDialog::labelText(const QString& english)
{
    static const QHash<QString, QString> texts = {
        {QStringLiteral("Narrowest width"), tr("Narrowest width")},
        {QStringLiteral("Area of windows to the outside"), tr("Area of windows to the outside")},
        {QStringLiteral("Windows to the outside / floor area"), tr("Windows to the outside / floor area")},
        {QStringLiteral("Area of windows and doors to the outside"), tr("Area of windows and doors to the outside")},
        {QStringLiteral("Windows and doors to the outside / floor area"), tr("Windows and doors to the outside / floor area")},
        {QStringLiteral("Widest gap"), tr("Widest gap")},
        {QStringLiteral("Riser"), tr("Riser")}, {QStringLiteral("Tread"), tr("Tread")},
        {QStringLiteral("2 risers + tread"), tr("2 risers + tread")},
        {QStringLiteral("Plot area"), tr("Plot area")}, {QStringLiteral("Building footprint"), tr("Building footprint")},
        {QStringLiteral("Footprint / plot area"), tr("Footprint / plot area")},
        {QStringLiteral("Floor area"), tr("Floor area")}, {QStringLiteral("Floor area / plot area"), tr("Floor area / plot area")},
        {QStringLiteral("Height above the project's zero"), tr("Height above the project's zero")},
        {QStringLiteral("Storeys"), tr("Storeys")},
        {QStringLiteral("Distance to the plot boundary"), tr("Distance to the plot boundary")}};
    return texts.contains(english) ? texts.value(english) : SchedulesDialog::translatedLabel(english);
}

QString RuleDialog::ruleText(const QJsonObject& rule, const QJsonArray& subjects)
{
    const QJsonArray fields = fieldsOf(rule.value("subject"), subjects);
    auto line = [&fields](const QJsonObject& l) {
        const QJsonObject f = l.value("field").toObject();
        const QString op = l.value("op").toString();
        QString text = fieldText(f, fields) + QLatin1Char(' ') + opText(op);
        if (!takesNoValue(op))
            text += QStringLiteral(" %1 %2").arg(valueText(l.value("value")), unitOf(kindOf(f, fields)));
        return text.trimmed();
    };
    QStringList when;
    for (const auto& c : rule.value("when").toArray())
        when << line(c.toObject());
    QString who = subjectText(rule.value("subject"));
    if (const QJsonObject count = rule.value("count").toObject(); !count.isEmpty())
        who += QStringLiteral(", %1 %2 %3").arg(countText(count.value("op").toString()).toLower(),
            QString::number(count.value("value").toInt()), perText(count.value("per").toString()));
    return QStringLiteral("%1 · %2").arg(when.isEmpty() ? who : QStringLiteral("%1 (%2)").arg(who, when.join(QStringLiteral(", "))), line(rule));
}

QJsonValue RuleDialog::subject() const
{
    const int at = m_subject->findText(m_subject->currentText().trimmed(), Qt::MatchFixedString);
    if (at >= 0 && !m_subject->itemData(at).toString().isEmpty())
        return m_subject->itemData(at).toString();
    QJsonArray classes;
    for (QString c : m_subject->currentText().split(QLatin1Char(','), Qt::SkipEmptyParts)) {
        c = c.trimmed();
        if (c.size() > 3 && c.startsWith(QLatin1String("Ifc"), Qt::CaseInsensitive))
            classes << (QStringLiteral("Ifc") + c.mid(3));
    }
    return classes.isEmpty() ? QJsonValue() : QJsonObject{{"classes", classes}};
}

QJsonArray RuleDialog::fields() const
{
    const QJsonValue s = subject();
    return s.isNull() ? QJsonArray() : fieldsOf(s, m_subjects);
}

void RuleDialog::subjectChanged()
{
    const QJsonArray f = fields();
    const bool building = subject().toString() == QLatin1String("building");
    m_limit->setFields(f);
    if (building)
        while (!m_when.isEmpty())
            delete m_when.takeLast()->parentWidget();
    for (RuleLine* line : std::as_const(m_when))
        line->setFields(f);
    m_addCondition->setEnabled(!building);
    const QString per = m_per->currentData().toString();
    m_per->clear();
    for (const char* p : {"building", "level", "dwelling"})
        if (qstrcmp(p, "dwelling") != 0 || subject().toString() == QLatin1String("rooms"))
            m_per->addItem(perText(QLatin1String(p)), QString::fromLatin1(p));
    m_per->setCurrentIndex(std::max(0, m_per->findData(per)));
    if (building)
        m_countOp->setCurrentIndex(0);
    m_countOp->setEnabled(!building);
    countChanged();
    validate();
}

void RuleDialog::countChanged()
{
    const bool counts = m_countOp->currentIndex() > 0;
    m_count->setEnabled(counts);
    m_per->setEnabled(counts);
}

RuleLine* RuleDialog::addCondition()
{
    auto* row = new QWidget(this);
    auto* layout = new QHBoxLayout(row);
    layout->setContentsMargins(0, 0, 0, 0);
    auto* line = new RuleLine(row);
    line->setFields(fields());
    auto* remove = new QToolButton(row);
    remove->setText(QStringLiteral("×"));
    remove->setToolTip(tr("Remove the condition"));
    remove->setAutoRaise(true);
    layout->addWidget(line, 1);
    layout->addWidget(remove);
    m_conditions->addWidget(row);
    m_when << line;
    connect(line, &RuleLine::changed, this, &RuleDialog::validate);
    connect(remove, &QToolButton::clicked, this, [this, row, line] {
        m_when.removeOne(line);
        row->hide();
        row->deleteLater();
        validate();
    });
    return line;
}

void RuleDialog::validate()
{
    if (m_ok)
        m_ok->setEnabled(!name().isEmpty() && !rule().isEmpty());
}

void RuleDialog::setRule(const QString& name, const QJsonObject& rule)
{
    m_name->setText(name);
    m_subject->setCurrentText(subjectText(rule.value("subject")));
    for (const auto& c : rule.value("when").toArray())
        addCondition()->setLine(c.toObject());
    m_limit->setLine(rule);
    const QJsonObject count = rule.value("count").toObject();
    m_countOp->setCurrentIndex(std::max(0, m_countOp->findData(count.value("op").toString())));
    if (!count.isEmpty()) {
        m_count->setValue(count.value("value").toInt());
        m_per->setCurrentIndex(std::max(0, m_per->findData(count.value("per").toString())));
    }
    m_severity->setCurrentIndex(std::max(0, m_severity->findData(rule.value("severity").toString())));
    m_reference->setText(rule.value("reference").toString());
    m_set->setText(rule.value("set").toString());
    m_quote->setText(rule.value("quote").toString());
    m_quote->setVisible(!m_quote->text().isEmpty());
    m_was = rule;
    validate();
}

QString RuleDialog::name() const
{
    return m_name->text().trimmed();
}

QJsonObject RuleDialog::rule() const
{
    const QJsonValue s = subject();
    QJsonObject out = m_limit->line();
    if (s.isNull() || out.isEmpty())
        return {};
    QJsonArray when;
    for (const RuleLine* line : m_when) {
        const QJsonObject c = line->line();
        if (c.isEmpty())
            return {};
        when.append(c);
    }
    out.insert("subject", s);
    out.insert("when", when);
    if (const QString op = m_countOp->currentData().toString(); !op.isEmpty())
        out.insert("count", QJsonObject{{"op", op}, {"value", m_count->value()}, {"per", m_per->currentData().toString()}});
    out.insert("severity", m_severity->currentData().toString());
    out.insert("reference", m_reference->text().trimmed());
    out.insert("enabled", m_was.value("enabled").toBool(true));
    if (const QString set = m_set->text().trimmed(); !set.isEmpty())
        out.insert("set", set);
    for (const char* key : {"source", "quote", "proposed"})
        if (m_was.contains(QLatin1String(key)))
            out.insert(QLatin1String(key), m_was.value(QLatin1String(key)));
    return out;
}

} // namespace kimbim
