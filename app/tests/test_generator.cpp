// SPDX-License-Identifier: GPL-3.0-or-later
// D415: the building generator: a brief, options with a plan, and the chosen one in the model as one undo step.
#include <QAction>
#include <QComboBox>
#include <QJsonDocument>
#include <QLabel>
#include <QPushButton>
#include <QSettings>
#include <QSpinBox>
#include <QStandardPaths>
#include <QTabBar>
#include <QTableWidget>
#include <QTemporaryDir>
#include <QTimer>
#include <QtTest>

#include "GeneratorDialog.h"
#include "MainWindow.h"
#include "PythonEngine.h"

using kimbim::GeneratorDialog;

namespace {

QJsonObject call(const char* fn, const QStringList& args = {})
{
    QString error;
    const QJsonObject r = kimbim::PythonEngine::instance().callJson(fn, args, &error).object();
    if (!r.value("ok").toBool(true))
        qWarning("%s: %s %s", fn, qPrintable(r.value("error").toString()), qPrintable(error));
    return r;
}

int count(const char* ifcClass)
{
    return call("count_entities", {QLatin1String(ifcClass)}).value("count").toInt();
}

void shot(QWidget* w, const char* name)
{
    if (qEnvironmentVariableIsSet("SHOT")) {
        QTest::qWait(300);
        w->grab().save(qEnvironmentVariable("SHOT") + QLatin1Char('/') + QLatin1String(name));
    }
}

} // namespace

class TestGenerator : public QObject {
    Q_OBJECT

private slots:
    void initTestCase()
    {
        QStandardPaths::setTestModeEnabled(true);
        QCoreApplication::setOrganizationName(QStringLiteral("NicBimTest"));
        QCoreApplication::setApplicationName(QStringLiteral("test_generator"));
        QSettings().clear();
        QString error;
        QVERIFY2(kimbim::PythonEngine::instance().start(&error), qPrintable(error));
    }
    void cleanupTestCase() { QSettings().clear(); }

    void anOptionIsChosenAndBuilt()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1300, 800);
        w.show();
        QVERIFY(w.newProject());
        bool seen = false;
        QTimer watch;
        watch.setInterval(100);
        connect(&watch, &QTimer::timeout, this, [&] {
            auto* d = qobject_cast<GeneratorDialog*>(QApplication::activeModalWidget());
            if (!d || seen)
                return;
            seen = true;
            QVERIFY(!d->createButton()->isEnabled()); // nothing is chosen yet
            d->findChild<QSpinBox*>(QStringLiteral("generatorStoreys"))->setValue(2);
            d->findChild<QDoubleSpinBox*>(QStringLiteral("generatorSetbackSide"))->setValue(2.0);
            shot(d, "generator_brief.png");
            d->findChild<QPushButton*>(QStringLiteral("generatorRun"))->click();
            QVERIFY(d->options()->rowCount() >= 2);
            QCOMPARE(d->findChild<QTabBar*>(QStringLiteral("generatorFloors"))->count(), 2);
            QVERIFY(d->createButton()->isEnabled());
            shot(d, "generator_options.png");
            d->options()->selectRow(1);
            d->findChild<QTabBar*>(QStringLiteral("generatorFloors"))->setCurrentIndex(1);
            shot(d, "generator_second.png");
            const int second = d->option();
            QVERIFY(second >= 0);
            d->findChild<QSpinBox*>(QStringLiteral("generatorStoreys"))->setValue(1); // another brief: its options are not made
            QCOMPARE(d->options()->rowCount(), 0);
            QVERIFY(!d->createButton()->isEnabled());
            d->findChild<QSpinBox*>(QStringLiteral("generatorStoreys"))->setValue(2);
            d->generate();
            d->options()->selectRow(1);
            QCOMPARE(d->option(), second); // the same brief gives the same options
            d->createButton()->click();
        });
        QCOMPARE(count("IfcWall"), 0);
        watch.start();
        w.generateBuildingDialog();
        watch.stop();
        QVERIFY(seen);
        QVERIFY(count("IfcWall") > 8);
        QCOMPARE(count("IfcStair"), 1);
        QCOMPARE(count("IfcRoof"), 1);
        QVERIFY(count("IfcSpace") >= 7);
        shot(&w, "generator_built.png");
        w.findChild<QAction*>(QStringLiteral("actionUndo"))->trigger(); // one step
        QCOMPARE(count("IfcWall"), 0);
        QCOMPARE(count("IfcStair"), 0);
    }

    void aBriefIsKeptAndFaultsAreShown()
    {
        const QJsonObject defaults{{"ok", true}, {"defaults", QJsonObject{{"kind", "house"}, {"storeys", 1}}},
            {"plot", QJsonArray{QJsonArray{0, 0}, QJsonArray{20, 0}, QJsonArray{20, 30}, QJsonArray{0, 30}}}};
        QJsonObject asked;
        GeneratorDialog d(defaults, {{"kind", "apartments"}, {"storeys", 4}, {"rooms", QJsonArray{QJsonObject{{"name", "Loft"}, {"area", 30}, {"count", 1}}}}},
            [&](const QJsonObject& brief) {
                asked = brief;
                return QJsonObject{{"ok", false}, {"error", "the room list needs one living room"}};
            });
        d.findChild<QComboBox*>(QStringLiteral("generatorFront"))->setCurrentIndex(2);
        d.generate();
        QCOMPARE(asked.value("kind").toString(), QStringLiteral("apartments"));
        QCOMPARE(asked.value("storeys").toInt(), 4);
        QCOMPARE(asked.value("front").toInt(), 2);
        QVERIFY(!asked.contains("plot")); // the site's boundary
        QCOMPARE(asked.value("rooms").toArray().size(), 1);
        QCOMPARE(d.findChild<QLabel*>(QStringLiteral("generatorMessage"))->text(), QStringLiteral("the room list needs one living room"));
        QCOMPARE(d.option(), -1);
    }
};

QTEST_MAIN(TestGenerator)
#include "test_generator.moc"
