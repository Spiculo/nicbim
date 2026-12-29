// SPDX-License-Identifier: GPL-3.0-or-later
// D395: the bill of quantities on sheets (kimbim.quantitysheets): choose the paper and the tables, and the
// sheets are laid out; run again, the same sheets are laid out for the model as it is.
#include <QCheckBox>
#include <QComboBox>
#include <QHBoxLayout>
#include <QLineEdit>
#include <QDialog>
#include <QDialogButtonBox>
#include <QFormLayout>
#include <QJsonArray>
#include <QJsonDocument>
#include <QListWidget>
#include <QPushButton>

#include <algorithm>

#include "MainWindow.h"
#include "Translations.h"
#include "StatusStrip.h"

namespace kimbim {

// The tables' names come from kimbim.quantitysheets.
[[maybe_unused]] static const char* const kTableNames[] = {
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Walls"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Curtain walls"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Slabs"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Roofs"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Finishes and ceilings"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Columns"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Beams"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Members and plates"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Foundations"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Stairs, ramps and railings"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Doors"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Windows"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Building materials"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Rooms"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Ducts"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Pipes"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Fixtures, terminals and devices"),
    QT_TRANSLATE_NOOP("kimbim::MainWindow", "Furniture"),
};

void MainWindow::quantitySheetsCommand()
{
    const QJsonObject state = bridge("quantity_sections");
    const QJsonArray sections = state.value("sections").toArray();
    if (sections.isEmpty()) {
        m_status->showMessage(tr("The model has nothing to count yet"));
        return;
    }
    QJsonObject options;
    if (!m_quiet) {
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Quantity sheets"));
        auto* form = new QFormLayout(&dialog);
        auto* paper = new QComboBox(&dialog);
        for (const auto& v : bridge("papers").value("papers").toArray())
            paper->addItem(v.toObject().value("label").toString(), v.toObject().value("name").toString());
        const QString before = state.value("paper").toString();
        paper->setCurrentIndex(std::max(0, paper->findData(before.isEmpty() ? QStringLiteral("A3") : before)));
        auto* list = new QListWidget(&dialog);
        const QJsonArray chosen = state.value("chosen").toArray();
        for (const auto& v : sections) {
            const QJsonObject s = v.toObject();
            auto* item = new QListWidgetItem(tr(s.value("name").toString().toUtf8().constData()), list);
            item->setData(Qt::UserRole, s.value("id").toString());
            item->setCheckState(chosen.isEmpty() || chosen.contains(s.value("id")) ? Qt::Checked : Qt::Unchecked);
        }
        form->addRow(tr("Paper:"), paper);
        form->addRow(tr("Tables:"), list);
        auto* language = new QComboBox(&dialog); // D400
        language->addItem(QStringLiteral("English"), QStringLiteral("en"));
        language->addItem(QStringLiteral("Español"), QStringLiteral("es"));
        language->setCurrentIndex(std::max(0, language->findData(before.isEmpty() ? currentLanguage() : state.value("language").toString())));
        form->addRow(tr("Language:"), language);
        auto* prices = new QCheckBox(tr("Prices"), &dialog);
        prices->setToolTip(tr("Set the prices in Cost estimate"));
        prices->setChecked(state.value("prices").toBool());
        auto* currency = new QLineEdit(state.value("currency").toString(), &dialog);
        currency->setMaxLength(8);
        currency->setPlaceholderText(tr("Currency"));
        currency->setEnabled(prices->isChecked());
        connect(prices, &QCheckBox::toggled, currency, &QWidget::setEnabled);
        auto* money = new QHBoxLayout;
        money->addWidget(prices);
        money->addWidget(currency);
        form->addRow(QString(), money);
        auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
        buttons->button(QDialogButtonBox::Ok)->setText(before.isEmpty() ? tr("Create") : tr("Update"));
        form->addRow(buttons);
        const auto wanted = [list] {
            QJsonArray out;
            for (int i = 0; i < list->count(); ++i)
                if (list->item(i)->checkState() == Qt::Checked)
                    out.append(list->item(i)->data(Qt::UserRole).toString());
            return out;
        };
        connect(list, &QListWidget::itemChanged, &dialog,
            [buttons, wanted] { buttons->button(QDialogButtonBox::Ok)->setEnabled(!wanted().isEmpty()); });
        connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
        connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
        if (dialog.exec() != QDialog::Accepted)
            return;
        options = {{"paper", paper->currentData().toString()}, {"sections", wanted()}, {"prices", prices->isChecked()},
            {"language", language->currentData().toString()}, {"currency", currency->text().trimmed()}};
    }
    const QJsonObject r = bridge("create_quantity_sheets",
        {QString::fromUtf8(QJsonDocument(options).toJson(QJsonDocument::Compact))});
    if (!r.value("ok").toBool()) {
        showError(tr("Quantity sheets"), r.value("error").toString());
        return;
    }
    m_pendingLabel = tr("Quantity sheets");
    afterEdit(r);
    m_pendingLabel.clear();
    refreshSheets(true);
    openSheet(r.value("sheets").toArray().first().toString());
}

} // namespace kimbim
