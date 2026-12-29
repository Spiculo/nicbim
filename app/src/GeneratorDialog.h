// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QDialog>
#include <QJsonArray>
#include <QJsonObject>
#include <QWidget>

#include <functional>

class QComboBox;
class QDoubleSpinBox;
class QFormLayout;
class QLabel;
class QListWidget;
class QPushButton;
class QSpinBox;
class QTabBar;
class QTableWidget;

namespace kimbim {

class LengthSpinBox;

// A floor of an option on its plot: walls, doors, windows, room names and areas.
class PlanPreview : public QWidget {
    Q_OBJECT
public:
    explicit PlanPreview(QWidget* parent = nullptr);
    void setPlot(const QJsonArray& points, int front); // world metres; `front`: the street side
    void setFloor(const QJsonObject& floor);
    QSize minimumSizeHint() const override { return {360, 260}; }

signals:
    void sidePicked(int side); // a side of the plot was clicked

protected:
    void paintEvent(QPaintEvent*) override;
    void mousePressEvent(QMouseEvent* event) override;

private:
    QTransform view() const;

    QJsonArray m_plot;
    QJsonObject m_floor;
    int m_front = 0;
};

// The building generator (D415): a room list and the limits of the plot, then options with their plan, area, cost and
// rule issues. generator.py makes them; the main window builds the chosen one.
class GeneratorDialog : public QDialog {
    Q_OBJECT
public:
    using Generate = std::function<QJsonObject(const QJsonObject& brief)>;
    GeneratorDialog(const QJsonObject& defaults, const QJsonObject& last, Generate generate, QWidget* parent = nullptr);

    QJsonObject brief() const;
    int option() const; // the id of the chosen one, -1 without
    void generate();
    QTableWidget* options() const { return m_options; }
    QTableWidget* rooms() const { return m_rooms; }
    QPushButton* createButton() const { return m_create; }

private:
    QWidget* briefPane(const QJsonObject& defaults);
    void setBrief(const QJsonObject& brief);
    void addRoom(const QString& name, double area, int count);
    void kindChanged();
    void showPlot();
    void showOption();
    void clearOptions(); // the brief changed: what is shown is of another one
    QJsonObject current() const;

    Generate m_generate;
    QJsonArray m_sitePlot;
    QJsonArray m_found;
    QFormLayout* m_form = nullptr;
    QComboBox *m_kind = nullptr, *m_front = nullptr, *m_roof = nullptr, *m_outer = nullptr, *m_inner = nullptr, *m_slab = nullptr;
    QSpinBox *m_storeys = nullptr, *m_perFloor = nullptr;
    LengthSpinBox *m_height = nullptr, *m_width = nullptr, *m_depth = nullptr, *m_setFront = nullptr, *m_setSide = nullptr,
                  *m_setBack = nullptr, *m_windows = nullptr, *m_maxHeight = nullptr;
    QDoubleSpinBox *m_coverage = nullptr, *m_ratio = nullptr, *m_pitch = nullptr;
    QTableWidget *m_rooms = nullptr, *m_options = nullptr;
    QLabel* m_message = nullptr;
    QTabBar* m_floors = nullptr;
    PlanPreview* m_preview = nullptr;
    QListWidget* m_issues = nullptr;
    QPushButton *m_run = nullptr, *m_create = nullptr;
    bool m_filling = false;
};

} // namespace kimbim
