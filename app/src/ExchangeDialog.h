// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QDialog>
#include <QJsonArray>
#include <QJsonObject>

#include <functional>

class QLabel;
class QLineEdit;
class QPushButton;
class QTreeWidget;
class QTreeWidgetItem;

namespace kimbim {

// The changes of an IFC file that comes back from another program (D414), by kind, each with a tick. exchange.py finds
// them; the main window applies the ticked ones.
class ExchangeDialog : public QDialog {
    Q_OBJECT
public:
    using Review = std::function<QJsonObject(const QString& sent)>; // the review again, against another sent file
    ExchangeDialog(const QJsonObject& review, const QString& file, const QString& sent, Review again, QWidget* parent = nullptr);

    QJsonArray chosen() const; // ids
    QString sent() const { return m_sentPath; }
    void setSent(const QString& path); // compares again
    QTreeWidget* changes() const { return m_changes; }
    QPushButton* applyButton() const { return m_apply; }

signals:
    void elementActivated(const QString& guid);

private:
    void fill(const QJsonObject& review);
    void count();
    static QString kindText(const QString& kind);

    Review m_again;
    QString m_file, m_sentPath;
    QLabel* m_summary;
    QLineEdit* m_sent;
    QTreeWidget* m_changes;
    QPushButton* m_apply;
};

} // namespace kimbim
