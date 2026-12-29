// SPDX-License-Identifier: GPL-3.0-or-later
// Model > Cost estimate (5D, D412): MainWindow members kept in their own file. The panel under the views has the bill and
// its cost over the construction schedule; costing.py works them out.
#include "MainWindow.h"

#include "CostPanel.h"
#include "DockLayout.h"
#include "StatusStrip.h"
#include "Viewport.h"

#include <QElapsedTimer>
#include <QFileDialog>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>

namespace kimbim {

namespace {
constexpr double kQuickSeconds = 0.4; // a slower bill waits for Refresh instead of holding every edit
}

CostPanel* MainWindow::costPanel()
{
    if (!m_cost) {
        m_cost = new CostPanel(this);
        m_dock->addBottom(QStringLiteral("cost"), tr("Cost estimate"), m_cost);
        connect(this, &MainWindow::loadFinished, m_cost, [this] { refreshCost(true); });
        connect(m_cost, &CostPanel::shown, this, [this] { refreshCost(true); });
        connect(m_cost, &CostPanel::refreshRequested, this, [this] { refreshCost(true); });
        connect(m_cost, &CostPanel::periodChanged, this, [this] {
            m_cost->setOverTime(bridge("cost_over_time", {m_cost->period()}));
        });
        connect(m_cost, &CostPanel::priceChanged, this, [this](const QJsonObject& row) {
            editCost("set_cost_rates", QString::fromUtf8(QJsonDocument(QJsonArray{row}).toJson(QJsonDocument::Compact)));
        });
        connect(m_cost, &CostPanel::currencyChanged, this, [this](const QString& code) { editCost("set_cost_currency", code); });
        connect(m_cost, &CostPanel::selectRequested, this, [this](const QStringList& guids) {
            m_viewport->selectGuids(guids);
            setSelection(guids);
        });
        connect(m_cost, &CostPanel::exportRequested, this, [this] {
            const QString path = QFileDialog::getSaveFileName(this, tr("Export the cost estimate"),
                QStringLiteral("cost.ifc"), tr("IFC files (*.ifc)"));
            if (!path.isEmpty())
                exportCost(path);
        });
    }
    m_dock->raisePanel(QStringLiteral("cost"));
    refreshCost(true);
    return m_cost;
}

void MainWindow::editCost(const char* fn, const QString& argument)
{
    const QJsonObject r = bridge(fn, {argument});
    if (!r.value("ok").toBool()) {
        refreshCost(true); // the table shows what was typed: back to what the project has
        showError(tr("Cost estimate"), r.value("error").toString());
        return;
    }
    afterEdit();
    refreshCost(true);
}

void MainWindow::refreshCost(bool now)
{
    if (!m_cost || !m_cost->isVisible())
        return;
    if (!now && m_costSeconds > kQuickSeconds) {
        m_cost->setStale(true);
        return;
    }
    QElapsedTimer timer;
    timer.start();
    const QJsonObject estimate = bridge("cost_estimate");
    m_cost->setEstimate(estimate.value("ok").toBool() ? estimate : QJsonObject());
    m_cost->setOverTime(bridge("cost_over_time", {m_cost->period()}));
    m_costSeconds = double(timer.elapsed()) / 1000.0;
}

bool MainWindow::exportCost(const QString& path)
{
    const QJsonObject r = bridgeInBackground("export_cost_ifc", {path, tr("Cost estimate")},
        tr("Exporting the IFC...\nLarge models can take a few minutes."));
    if (!r.value("ok").toBool()) {
        showError(tr("Could not export"), r.value("error").toString());
        return false;
    }
    m_status->showMessage(tr("Exported %1").arg(QFileInfo(path).fileName()));
    return true;
}

} // namespace kimbim
