// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QAbstractScrollArea>
#include <QDate>
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QStringList>
#include <QVector>
#include <QWidget>

class QAction;
class QDateEdit;
class QSlider;
class QSpinBox;
class QToolButton;
class QTreeWidget;
class QTreeWidgetItem;

namespace kimbim {

// The colour of a task kind (construct, demolish, temporary, work): its bar and its elements in the 3D view.
QColor constructionColour(const QString& kind);

// The bars of the construction schedule, a row for each row of the task table beside it (D411).
class GanttChart : public QAbstractScrollArea {
    Q_OBJECT
public:
    explicit GanttChart(QTreeWidget* table, QWidget* parent = nullptr);

    void setTasks(const QJsonArray& tasks, const QJsonArray& workdays, const QJsonArray& holidays);
    void setDate(const QDate& date); // the line of the day the 3D view shows; an invalid date hides it
    QDate date() const { return m_date; }
    void fit(); // the whole schedule in the width
    double dayWidth() const { return m_dayWidth; }
    QRect barRect(const QString& task) const; // in the viewport (empty when its row is not shown)
    QDate dateAt(int x) const;

signals:
    void taskMoved(const QString& task, const QDate& start);
    void taskResized(const QString& task, const QDate& finish);
    void dateClicked(const QDate& date); // on the header

protected:
    void paintEvent(QPaintEvent* event) override;
    void resizeEvent(QResizeEvent* event) override;
    void mousePressEvent(QMouseEvent* event) override;
    void mouseMoveEvent(QMouseEvent* event) override;
    void mouseReleaseEvent(QMouseEvent* event) override;
    void wheelEvent(QWheelEvent* event) override;
    void scrollContentsBy(int dx, int dy) override;

private:
    struct Bar {
        QJsonObject task;
        QDate start, finish;
        QTreeWidgetItem* item = nullptr;
    };
    enum class Drag { None, Move, Finish, Date };

    int headerHeight() const;
    double xOf(const QDate& date) const; // the left edge of the day
    QRectF barOf(const Bar& bar, int shiftStart = 0, int shiftFinish = 0) const;
    void updateScroll();
    void setDayWidth(double width, double keepX);
    const Bar* barAt(const QPoint& pos, Drag* part) const;
    void paintHeader(QPainter& p) const;

    QTreeWidget* m_table;
    QVector<Bar> m_bars;
    QHash<QString, int> m_index;
    QVector<bool> m_works = QVector<bool>(8, true); // by ISO weekday
    QSet<QDate> m_holidays;
    QDate m_first, m_last, m_date;
    double m_dayWidth = 6.0;
    bool m_fitted = true; // until the user zooms, the schedule fills the width
    Drag m_drag = Drag::None;
    QString m_dragTask;
    QPoint m_dragFrom;
    int m_dragDays = 0;
};

// The construction schedule (D411): the tasks, their bars, and the day the 3D view shows. The panel only shows and asks;
// the main window edits the model and colours the view.
class ConstructionPanel : public QWidget {
    Q_OBJECT
public:
    explicit ConstructionPanel(QWidget* parent = nullptr);

    void setSchedule(const QJsonObject& schedule); // sequencing.construction_schedule
    const QJsonObject& schedule() const { return m_schedule; }
    QJsonArray tasks() const { return m_schedule.value("tasks").toArray(); }
    QStringList selectedTasks() const; // ids
    void selectTask(const QString& id);
    QTreeWidget* table() const { return m_table; }
    GanttChart* chart() const { return m_chart; }

    // The simulation's day: an invalid date is the model as it is.
    void setDate(const QDate& date);
    void setPlaying(bool playing);
    double daysPerSecond() const;
    QStringList workOn(const QDate& date) const; // the tasks at work that day

signals:
    void addRequested();
    void deleteRequested(const QStringList& tasks);
    void changeRequested(const QString& task, const QJsonObject& fields); // sequencing.save_construction_task's fields
    void assignRequested(const QString& task);
    void unassignRequested(const QString& task);
    void selectElementsRequested(const QStringList& guids);
    void selectUnscheduledRequested();
    void generateRequested();
    void importRequested();
    void calendarRequested();
    void videoRequested();
    void dateRequested(const QDate& date);
    void playRequested(bool on);
    void stopRequested();
    void shown();
    void hidden();

protected:
    void showEvent(QShowEvent* event) override;
    void hideEvent(QHideEvent* event) override;

private:
    void updateActions();
    QDate limit(const char* key) const;

    QJsonObject m_schedule;
    QHash<QString, QJsonObject> m_byId;
    QTreeWidget* m_table;
    GanttChart* m_chart;
    QToolButton* m_play;
    QToolButton* m_stop;
    QToolButton* m_video;
    QSlider* m_slider;
    QDateEdit* m_dateEdit;
    QSpinBox* m_speed;
    QAction* m_delete;
    QAction* m_assign;
    QAction* m_unassign;
    QAction* m_select;
    QAction* m_indent;
    QAction* m_outdent;
    bool m_filling = false;
    bool m_playing = false;
};

} // namespace kimbim
