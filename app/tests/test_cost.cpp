// SPDX-License-Identifier: GPL-3.0-or-later
// D412: the cost estimate in the main window: prices, totals, what is missing, cost over the schedule, export.
#include <QAction>
#include <QComboBox>
#include <QLabel>
#include <QLineEdit>
#include <QSignalSpy>
#include <QStandardPaths>
#include <QTableWidget>
#include <QTemporaryDir>
#include <QtTest>

#include "CostPanel.h"
#include "MainWindow.h"
#include "PythonEngine.h"
#include "Viewport.h"

using kimbim::CostPanel;

namespace {

QAction* action(QWidget& w, const char* name)
{
    QAction* a = w.findChild<QAction*>(QString::fromLatin1(name));
    if (!a)
        qFatal("missing action %s", name);
    return a;
}

int rowOf(CostPanel* p, const QString& type)
{
    for (int i = 0; i < p->table()->rowCount(); ++i)
        if (p->table()->item(i, 0)->text() == type)
            return i;
    return -1;
}

QString cell(CostPanel* p, const QString& type, int column)
{
    const int i = rowOf(p, type);
    return i < 0 ? QString() : p->table()->item(i, column)->text();
}

void type(CostPanel* p, const QString& name, int column, const QVariant& value)
{
    p->table()->item(rowOf(p, name), column)->setData(Qt::UserRole, value);
}

const QString kWall = QStringLiteral("Exterior 300");

} // namespace

class TestCost : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    QString m_house;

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

    void pricesTheHouse()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1500, 950);
        w.show();
        QVERIFY(QTest::qWaitForWindowExposed(&w));
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(m_house);
        QVERIFY(done.wait(120000));
        action(w, "actionCostEstimate")->trigger();
        CostPanel* p = w.costPanel();
        QVERIFY(p->isVisible());
        QVERIFY(rowOf(p, kWall) >= 0);
        QCOMPARE(cell(p, kWall, 8), QStringLiteral("—"));
        auto* missing = p->findChild<QLabel*>(QStringLiteral("costMissing"));
        QVERIFY(!missing->text().isEmpty()); // an incomplete total says so
        QCOMPARE(p->totalText(), QStringLiteral("Total: 0.00"));

        type(p, kWall, 2, QStringLiteral("m2"));
        QTRY_COMPARE(cell(p, kWall, 2), QStringLiteral("m²"));
        type(p, kWall, 3, 10.0);
        QTRY_COMPARE(cell(p, kWall, 7), QStringLiteral("10.00"));
        type(p, kWall, 4, 20.5);
        QTRY_COMPARE(cell(p, kWall, 7), QStringLiteral("30.50"));
        const double area = cell(p, kWall, 1).toDouble();
        QVERIFY(area > 50);
        QVERIFY(std::abs(cell(p, kWall, 8).toDouble() - area * 30.5) < 0.5);
        QVERIFY(w.isWindowModified());

        auto* currency = p->findChild<QLineEdit*>(QStringLiteral("costCurrency"));
        currency->setText(QStringLiteral("uyu"));
        emit currency->editingFinished();
        QCOMPARE(currency->text(), QStringLiteral("UYU"));
        QVERIFY(p->totalText().contains(QStringLiteral("UYU")));

        // a length for a wall is right, for a door there is none: it is marked, not counted as zero in silence
        p->table()->selectRow(rowOf(p, kWall));
        action(*p, "costSelect")->trigger();
        QVERIFY(w.selection().size() > 1);
        QVERIFY(!action(*p, "costUnmeasured")->isEnabled());

        QCOMPARE(p->chart()->barCount(), 0); // no schedule yet
        QVERIFY(w.generateConstruction(QDate(2026, 1, 5), false));
        QVERIFY(p->chart()->barCount() > 0);
        auto* period = p->findChild<QComboBox*>(QStringLiteral("costPeriod"));
        const int months = p->chart()->barCount();
        period->setCurrentIndex(period->findData(QStringLiteral("day")));
        QVERIFY(p->chart()->barCount() > months);

        const QString out = m_tmp.filePath(QStringLiteral("cost.ifc"));
        QVERIFY(w.exportCost(out));
        QFile f(out);
        QVERIFY(f.open(QIODevice::ReadOnly) && f.readAll().contains("IFCCOSTSCHEDULE"));

        action(w, "actionUndo")->trigger(); // the schedule
        QCOMPARE(p->chart()->barCount(), 0);
        action(w, "actionUndo")->trigger(); // the currency
        action(w, "actionUndo")->trigger(); // the material
        QCOMPARE(cell(p, kWall, 7), QStringLiteral("10.00"));
        if (qEnvironmentVariableIsSet("SHOT")) {
            action(w, "actionRedo")->trigger();
            action(w, "actionRedo")->trigger();
            action(w, "actionRedo")->trigger();
            period->setCurrentIndex(period->findData(QStringLiteral("week")));
            QTest::qWait(400);
            w.grab().save(qEnvironmentVariable("SHOT") + QStringLiteral("/cost.png"));
        }
        QVERIFY(w.newProject());
        QCOMPARE(rowOf(p, kWall), -1);
    }
};

QTEST_MAIN(TestCost)
#include "test_cost.moc"
