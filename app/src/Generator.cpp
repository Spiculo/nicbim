// SPDX-License-Identifier: GPL-3.0-or-later
// The building generator (D415): MainWindow members kept in their own file. generator.py makes, checks and builds the options.
#include "MainWindow.h"

#include "GeneratorDialog.h"
#include "StatusStrip.h"
#include "Viewport.h"

#include <QJsonDocument>
#include <QSettings>

namespace kimbim {

namespace {
QString text(const QJsonObject& o)
{
    return QString::fromUtf8(QJsonDocument(o).toJson(QJsonDocument::Compact));
}
} // namespace

void MainWindow::generateBuildingDialog()
{
    if (m_loading)
        return;
    const QJsonObject defaults = bridge("building_defaults");
    if (!defaults.value("ok").toBool()) {
        showError(tr("Generate building"), defaults.value("error").toString());
        return;
    }
    const QString key = QStringLiteral("generator/brief");
    const QJsonObject last = QJsonDocument::fromJson(QSettings().value(key).toByteArray()).object();
    GeneratorDialog dialog(defaults, last, [this](const QJsonObject& brief) {
        return bridgeInBackground("generate_buildings", {text(brief)}, tr("Making and checking the options..."));
    }, this);
    const bool create = dialog.exec() == QDialog::Accepted && dialog.option() >= 0;
    const QJsonObject brief = dialog.brief();
    QJsonObject kept = brief;
    for (const char* own : {"names", "front", "outer_type", "inner_type", "slab_type"}) // of this project or language
        kept.remove(QLatin1String(own));
    QSettings().setValue(key, QJsonDocument(kept).toJson(QJsonDocument::Compact));
    if (create)
        createBuilding(brief, dialog.option());
}

bool MainWindow::createBuilding(const QJsonObject& brief, int option)
{
    const QJsonObject r = bridgeInBackground("create_building", {text(brief), QString::number(option)}, tr("Building the option..."));
    if (!r.value("ok").toBool()) {
        showError(tr("Generate building"), r.value("error").toString());
        return false;
    }
    m_pendingLabel = tr("Generate building");
    afterEdit(r);
    m_viewport->fitAll();
    m_status->showMessage(tr("Building created: %n element(s)", nullptr, r.value("changed").toInt()));
    return true;
}

} // namespace kimbim
