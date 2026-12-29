// SPDX-License-Identifier: GPL-3.0-or-later
// D411: the construction schedule in the main window: the tasks and their bars, the 3D view on a day, playback, video.
#include <QAction>
#include <QDateEdit>
#include <QJsonArray>
#include <QJsonObject>
#include <QPointer>
#include <QSignalSpy>
#include <QSpinBox>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTreeWidget>
#include <QtTest>

#include "ConstructionPanel.h"
#include "MainWindow.h"
#include "PythonEngine.h"
#include "Viewport.h"

using kimbim::ConstructionPanel;

namespace {

QAction* action(QWidget& w, const char* name)
{
    QAction* a = w.findChild<QAction*>(QString::fromLatin1(name));
    if (!a)
        qFatal("missing action %s", name);
    return a;
}

QJsonObject task(ConstructionPanel* p, const QString& code)
{
    for (const auto& v : p->tasks())
        if (v.toObject().value("code").toString() == code)
            return v.toObject();
    return {};
}

QTreeWidgetItem* row(ConstructionPanel* p, const QString& code)
{
    for (QTreeWidgetItemIterator it(p->table()); *it; ++it)
        if ((*it)->text(0) == code)
            return *it;
    return nullptr;
}

const QDate kStart(2026, 1, 5); // a Monday

} // namespace

class TestConstruction : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    QString m_house;

    void open(kimbim::MainWindow& w)
    {
        w.resize(1400, 900);
        w.show();
        QVERIFY(QTest::qWaitForWindowExposed(&w));
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(m_house);
        QVERIFY(done.wait(120000));
    }

private slots:
    void initTestCase()
    {
        QStandardPaths::setTestModeEnabled(true);
        QLocale::setDefault(QLocale::c());
        QString error;
        QVERIFY2(kimbim::PythonEngine::instance().start(&error), qPrintable(error));
        m_house = m_tmp.filePath(QStringLiteral("house.ifc"));
        QVERIFY(kimbim::PythonEngine::instance().callJson("_write_sample_house", {m_house}, &error).object().value("ok").toBool());
    }

    void editsTheTasks()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        open(w);
        action(w, "actionConstructionSequence")->trigger();
        ConstructionPanel* p = w.constructionPanel();
        QVERIFY(p->isVisible());
        QCOMPARE(p->tasks().size(), 0);
        QVERIFY(!w.findChild<QWidget*>(QStringLiteral("constructionPlay"))->isEnabled());

        action(*p, "constructionAdd")->trigger();
        QCOMPARE(p->selectedTasks().size(), 1);
        action(*p, "constructionAdd")->trigger(); // after the first one
        QCOMPARE(p->tasks().size(), 2);
        QCOMPARE(task(p, "2").value("links").toString(), QStringLiteral("1"));

        // typed in the table: the change is made after the editor has closed
        row(p, "1")->setData(4, Qt::EditRole, kStart);
        QTRY_COMPARE(task(p, "1").value("start").toString(), QStringLiteral("2026-01-05"));
        row(p, "1")->setData(3, Qt::EditRole, 5);
        QTRY_COMPARE(task(p, "1").value("finish").toString(), QStringLiteral("2026-01-09"));
        row(p, "2")->setData(3, Qt::EditRole, 3);
        QTRY_COMPARE(task(p, "2").value("finish").toString(), QStringLiteral("2026-01-14"));
        row(p, "2")->setData(1, Qt::EditRole, QStringLiteral("Walls"));
        QTRY_COMPARE(task(p, "2").value("name").toString(), QStringLiteral("Walls"));

        // a link that goes round is refused, and the table shows the model again
        row(p, "1")->setData(6, Qt::EditRole, QStringLiteral("2"));
        QTRY_COMPARE(row(p, "1")->text(6), QString());

        // the selected elements belong to a task
        const QStringList some = w.viewport()->guids().mid(0, 2);
        w.setSelection(some);
        p->selectTask(task(p, "2").value("id").toString());
        action(*p, "constructionAssign")->trigger();
        QCOMPARE(task(p, "2").value("elements").toArray().size(), 2);
        w.setSelection({});
        action(*p, "constructionSelect")->trigger();
        QStringList chosen = w.selection(), wanted = some;
        chosen.sort();
        wanted.sort();
        QCOMPARE(chosen, wanted);
        action(*p, "constructionUnassign")->trigger();
        QCOMPARE(task(p, "2").value("elements").toArray().size(), 0);

        action(*p, "constructionIndent")->trigger(); // refused: 2 waits for 1, which would hold it
        action(w, "actionUndo")->trigger();
        QVERIFY(!p->tasks().isEmpty());
        p->selectTask(task(p, "2").value("id").toString());
        action(*p, "constructionDelete")->trigger();
        QCOMPARE(p->tasks().size(), 1);
        action(w, "actionUndo")->trigger(); // the panel follows undo
        QCOMPARE(p->tasks().size(), 2);
    }

    void dragsTheBars()
    {
        kimbim::MainWindow w(nullptr, true);
        open(w);
        ConstructionPanel* p = w.constructionPanel();
        action(*p, "constructionAdd")->trigger();
        const QString id = task(p, "1").value("id").toString();
        row(p, "1")->setData(3, Qt::EditRole, 10);
        QTRY_COMPARE(task(p, "1").value("days").toInt(), 10);
        row(p, "1")->setData(4, Qt::EditRole, kStart);
        QTRY_COMPARE(task(p, "1").value("start").toString(), QStringLiteral("2026-01-05"));
        kimbim::GanttChart* chart = p->chart();
        QWidget* area = chart->viewport();
        QRect bar = chart->barRect(id);
        QVERIFY2(!bar.isEmpty(), "the bar is drawn");
        QCOMPARE(chart->dateAt(bar.left() + 2), kStart);
        const auto drag = [&](QPoint from, int days) {
            const QPoint to = from + QPoint(int(std::lround(days * chart->dayWidth())), 0);
            QTest::mousePress(area, Qt::LeftButton, {}, from);
            QTest::mouseMove(area, to);
            QTest::mouseRelease(area, Qt::LeftButton, {}, to);
        };
        drag(bar.center(), 7);
        QCOMPARE(task(p, "1").value("start").toString(), QStringLiteral("2026-01-12"));
        QCOMPARE(task(p, "1").value("days").toInt(), 10);
        bar = chart->barRect(id);
        drag(QPoint(bar.right() - 1, bar.center().y()), -7);
        QCOMPARE(task(p, "1").value("start").toString(), QStringLiteral("2026-01-12"));
        QCOMPARE(task(p, "1").value("days").toInt(), 5);
    }

    void showsTheBuildingOnADay()
    {
        kimbim::MainWindow w(nullptr, true);
        open(w);
        kimbim::Viewport* v = w.viewport();
        const int all = v->visibleElementCount(), plain = v->coloredCount();
        ConstructionPanel* p = w.constructionPanel();
        QVERIFY(w.generateConstruction(kStart, false));
        QVERIFY(p->tasks().size() > 5);
        QCOMPARE(v->visibleElementCount(), all); // making a schedule does not start the simulation
        QVERIFY(!w.constructionDate().isValid());

        w.showConstructionDate(kStart);
        const int first = v->visibleElementCount();
        QVERIFY(first < all);
        const int coloured = v->coloredCount();
        QVERIFY(coloured > 0);
        QTest::qWait(500); // D429: the live session's timer runs, with no session: the colours stay
        QCOMPARE(v->coloredCount(), coloured);
        QCOMPARE(w.findChild<QDateEdit*>(QStringLiteral("constructionDate"))->date(), kStart);
        const QDate finish = QDate::fromString(p->schedule().value("finish").toString(), Qt::ISODate);
        w.showConstructionDate(kStart.addDays(kStart.daysTo(finish) / 2));
        const int half = v->visibleElementCount();
        QVERIFY(first < half && half < all);
        w.showConstructionDate(finish.addDays(1));
        QCOMPARE(v->visibleElementCount(), all);
        QCOMPARE(v->coloredCount(), plain);
        w.showConstructionDate(kStart); // back in time
        QCOMPARE(v->visibleElementCount(), first);

        // an edit while a day is shown: the plan moves, the day stays
        row(p, "1")->setExpanded(true);
        w.showConstructionDate(kStart.addDays(3));
        QCOMPARE(w.constructionDate(), kStart.addDays(3));
        action(w, "actionUndo")->trigger(); // no schedule any more: the model as it is
        QCOMPARE(p->tasks().size(), 0);
        QVERIFY(!w.constructionDate().isValid());
        QCOMPARE(v->visibleElementCount(), all);
        action(w, "actionRedo")->trigger();

        // play: the days pass and it ends by itself with the finished building
        w.findChild<QSpinBox*>(QStringLiteral("constructionSpeed"))->setValue(1000);
        w.playConstruction(true);
        QTRY_COMPARE_WITH_TIMEOUT(w.constructionDate(), finish.addDays(1), 20000);
        QCOMPARE(v->visibleElementCount(), all);
        w.showConstructionDate(kStart);
        w.stopConstruction();
        QCOMPARE(v->visibleElementCount(), all);
        QCOMPARE(v->coloredCount(), plain);

        w.showConstructionDate(kStart);
        p->hide(); // closing the panel ends the simulation
        QVERIFY(!w.constructionDate().isValid());
        QCOMPARE(v->visibleElementCount(), all);
    }

    void aNewProjectHasAnEmptyPanel()
    {
        kimbim::MainWindow w(nullptr, true);
        open(w);
        ConstructionPanel* p = w.constructionPanel();
        QVERIFY(w.generateConstruction(kStart, false));
        w.showConstructionDate(kStart);
        QVERIFY(w.newProject());
        QTRY_COMPARE(p->tasks().size(), 0);
        QVERIFY(!w.constructionDate().isValid());
    }

    void closesWhileADayIsShown()
    {
        QPointer<ConstructionPanel> p;
        {
            kimbim::MainWindow w(nullptr, true);
            open(w);
            p = w.constructionPanel();
            QVERIFY(w.generateConstruction(kStart, false));
            w.playConstruction(true);
            QVERIFY(w.constructionDate().isValid());
        }
        QVERIFY(!p);
    }

    void rendersAVideo()
    {
        if (!kimbim::PythonEngine::instance().callJson("ffmpeg_state", {}).object().value("found").toBool())
            QSKIP("ffmpeg is not installed");
        kimbim::MainWindow w(nullptr, true);
        open(w);
        w.constructionPanel();
        QVERIFY(w.generateConstruction(kStart, false));
        if (w.viewport()->renderImage(64, 48).isNull())
            QSKIP("no OpenGL here");
        const QString out = m_tmp.filePath(QStringLiteral("works.mp4"));
        QVERIFY(w.renderConstruction(out, 1, 10, QSize(320, 240)));
        QVERIFY(QFileInfo(out).size() > 0);
        QVERIFY(!w.constructionDate().isValid()); // the view is as it was
    }
};

QTEST_MAIN(TestConstruction)
#include "test_construction.moc"
