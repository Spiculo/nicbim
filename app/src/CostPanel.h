// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QJsonArray>
#include <QJsonObject>
#include <QStringList>
#include <QWidget>

class QAction;
class QComboBox;
class QLabel;
class QLineEdit;
class QTableWidget;

namespace kimbim {

// The cost of the works in each period (bars, stacked by labour, material...) and the sum up to it (the line). D412.
class CostChart : public QWidget {
    Q_OBJECT
public:
    explicit CostChart(QWidget* parent = nullptr);
    void setData(const QJsonObject& data); // costing.cost_over_time
    int barCount() const { return int(m_periods.size()); }
    QSize minimumSizeHint() const override { return {160, 80}; }

protected:
    void paintEvent(QPaintEvent* event) override;
    bool event(QEvent* event) override; // the tooltip of a period

private:
    QRectF plot() const;
    QString periodName(const QJsonObject& p) const;

    QJsonArray m_periods;
    QString m_period, m_currency;
    double m_unscheduled = 0;
};

// The bill of quantities (D412): a row for each type with its price, and the cost over the construction schedule. The
// panel only shows and asks; the main window changes the project.
class CostPanel : public QWidget {
    Q_OBJECT
public:
    explicit CostPanel(QWidget* parent = nullptr);

    void setEstimate(const QJsonObject& estimate); // costing.cost_estimate
    void setOverTime(const QJsonObject& data) { m_chart->setData(data); }
    void setStale(bool stale); // a big model changed: the numbers wait for Refresh
    QString period() const;
    QTableWidget* table() const { return m_table; }
    CostChart* chart() const { return m_chart; }
    QString totalText() const;
    static QString money(double value, const QString& currency = QString());

signals:
    void priceChanged(const QJsonObject& row); // costing.set_cost_rates' row
    void currencyChanged(const QString& code);
    void periodChanged();
    void selectRequested(const QStringList& guids);
    void exportRequested();
    void refreshRequested();
    void shown();

protected:
    void showEvent(QShowEvent* event) override;

private:
    QStringList guidsOf(const char* key) const; // of the chosen rows
    void updateActions();

    QJsonObject m_estimate;
    QTableWidget* m_table;
    CostChart* m_chart;
    QLabel* m_total;
    QLabel* m_missing;
    QLineEdit* m_currency;
    QComboBox* m_period;
    QAction* m_select;
    QAction* m_selectUnmeasured;
    QAction* m_export;
    QAction* m_refresh;
    bool m_filling = false;
};

} // namespace kimbim
