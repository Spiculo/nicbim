// SPDX-License-Identifier: GPL-3.0-or-later
// The IFC round trip with Revit, Archicad and others (D414): MainWindow members kept in their own file. exchange.py compares
// the returned file and applies the chosen changes.
#include "MainWindow.h"

#include "ExchangeDialog.h"
#include "StatusStrip.h"
#include "Viewport.h"

#include <QFileDialog>
#include <QFileInfo>
#include <QJsonDocument>
#include <QSettings>

namespace kimbim {

QString MainWindow::sentFileKey()
{
    const QString project = bridge("spatial_tree").value("guid").toString(); // the IfcProject: it stays when the file is renamed
    return project.isEmpty() ? QString() : QStringLiteral("exchange/sent/") + QString::fromLatin1(project.toUtf8().toHex());
}

void MainWindow::rememberSentFile(const QString& path)
{
    if (const QString key = sentFileKey(); !key.isEmpty())
        QSettings().setValue(key, QFileInfo(path).absoluteFilePath());
}

QJsonObject MainWindow::reviewReturned(const QString& path, const QString& sent)
{
    return bridgeInBackground("review_file", {path, sent},
        tr("Comparing %1...\nLarge models can take a few minutes.").arg(QFileInfo(path).fileName()));
}

bool MainWindow::reviewReturnedFile(const QString& path)
{
    const QString key = sentFileKey();
    QString sent = key.isEmpty() ? QString() : QSettings().value(key).toString();
    if (!QFileInfo::exists(sent) || QFileInfo(sent) == QFileInfo(path))
        sent.clear();
    QJsonObject r = reviewReturned(path, sent);
    if (!r.value("ok").toBool() && !sent.isEmpty()) { // the remembered file is of no use
        sent.clear();
        r = reviewReturned(path, sent);
    }
    if (!r.value("ok").toBool()) {
        showError(tr("Could not compare the file"), r.value("error").toString());
        return false;
    }
    if (r.value("total").toInt() == 0 && !m_quiet) {
        m_status->showMessage(tr("%1 has no changes").arg(QFileInfo(path).fileName()));
        return true;
    }
    ExchangeDialog dialog(r, path, sent, [this, path](const QString& other) { return reviewReturned(path, other); }, this);
    connect(&dialog, &ExchangeDialog::elementActivated, this, [this](const QString& guid) { showIssue({guid}); });
    if (dialog.exec() != QDialog::Accepted)
        return false;
    return applyReturned(dialog.chosen());
}

bool MainWindow::applyReturned(const QJsonArray& ids)
{
    const QJsonObject r = bridgeInBackground("apply_changes",
        {QString::fromUtf8(QJsonDocument(ids).toJson(QJsonDocument::Compact))}, tr("Applying the changes..."));
    if (!r.value("ok").toBool()) {
        showError(tr("Could not apply the changes"), r.value("error").toString());
        return false;
    }
    afterEdit(r);
    const QJsonArray failed = r.value("failed").toArray();
    m_status->showMessage(tr("%n change(s) applied", nullptr, r.value("applied").toInt()));
    if (!failed.isEmpty()) {
        QStringList lines;
        for (const auto& v : failed)
            lines << QStringLiteral("%1: %2").arg(v.toObject().value("label").toString(), v.toObject().value("error").toString());
        showError(tr("%n change(s) could not be applied", nullptr, int(failed.size())), lines.join(QLatin1Char('\n')));
    }
    return true;
}

void MainWindow::reviewReturnedDialog()
{
    if (m_loading || m_loadedElements == 0) {
        m_status->showMessage(tr("Open a model first"));
        return;
    }
    const QString path = QFileDialog::getOpenFileName(this, tr("The IFC file that came back"), QString(), tr("IFC files (*.ifc)"));
    if (!path.isEmpty())
        reviewReturnedFile(path);
}

} // namespace kimbim
