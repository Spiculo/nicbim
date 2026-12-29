// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QDialog>
#include <QJsonArray>
#include <QJsonObject>
#include <QList>

class QComboBox;
class QLabel;
class QLineEdit;
class QPushButton;
class QSpinBox;
class QVBoxLayout;

namespace kimbim {

// One line of a rule (D413): a field, a comparison and a value. A field that is not in the list is typed as
// "Property set.Property".
class RuleLine : public QWidget {
    Q_OBJECT
public:
    explicit RuleLine(QWidget* parent = nullptr);
    void setFields(const QJsonArray& fields); // [{field, label, kind}]; keeps the current one if it is still there
    void setLine(const QJsonObject& line);    // {field, op, value}
    QJsonObject line() const;                 // {} while it is not complete

signals:
    void changed();

private:
    void fieldChanged();
    QJsonObject field() const;
    QComboBox* m_field;
    QComboBox* m_op;
    QLineEdit* m_value;
    QLabel* m_unit;
    QString m_kind;
};

// A project rule (D413): what elements, only when, what they must have, and how serious it is.
class RuleDialog : public QDialog {
    Q_OBJECT
public:
    RuleDialog(const QJsonArray& subjects, const QStringList& classes, QWidget* parent = nullptr);
    void setRule(const QString& name, const QJsonObject& rule);
    QString name() const;
    QJsonObject rule() const; // {} while it is not complete
    static QString subjectText(const QJsonValue& subject);
    static QString labelText(const QString& english); // a field's label, translated
    // "Rooms · Narrowest width at least 2.5 m", for the panel's list
    static QString ruleText(const QJsonObject& rule, const QJsonArray& subjects);

private:
    QJsonValue subject() const;
    QJsonArray fields() const;
    void subjectChanged();
    void countChanged();
    RuleLine* addCondition();
    void validate();
    QJsonArray m_subjects;
    QLineEdit* m_name;
    QComboBox* m_subject;
    QVBoxLayout* m_conditions;
    QPushButton* m_addCondition;
    QList<RuleLine*> m_when;
    RuleLine* m_limit;
    QComboBox* m_countOp; // D433: all of them, or how many
    QSpinBox* m_count;
    QComboBox* m_per;
    QComboBox* m_severity;
    QLineEdit* m_reference;
    QLineEdit* m_set;
    QLabel* m_quote;
    QPushButton* m_ok;
    QJsonObject m_was; // the rule given: what the dialog does not show stays
};

} // namespace kimbim
