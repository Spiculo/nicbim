// SPDX-License-Identifier: GPL-3.0-or-later
// D81: the Checks panel on the sample house: schema, model checks and a clash set run in the
// background; clicking an issue selects its elements and zooms to them; IDS files and their report.
#include <QAction>
#include <QComboBox>
#include <QFile>
#include <QGuiApplication>
#include <QLineEdit>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMenu>
#include <QPushButton>
#include <QSignalSpy>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QToolButton>
#include <QTreeWidget>
#include <QtTest>

#include <functional>

#include "ChecksPanel.h"
#include "DockLayout.h"
#include "MainWindow.h"
#include "PythonEngine.h"
#include "RuleDialog.h"
#include "Viewport.h"

namespace {

QStringList sorted(QStringList l)
{
    l.sort();
    return l;
}

const char* idsText(); // below the test class: moc does not read raw strings

} // namespace

class TestChecks : public QObject {
    Q_OBJECT
private slots:
    void initTestCase()
    {
        QStandardPaths::setTestModeEnabled(true);
        QString error;
        QVERIFY2(kimbim::PythonEngine::instance().start(&error), qPrintable(error));
        QVERIFY(m_tmp.isValid());
        m_house = m_tmp.filePath(QStringLiteral("house.ifc"));
        const QJsonObject made = kimbim::PythonEngine::instance().callJson("_write_sample_house", {m_house}, &error).object();
        QVERIFY2(made.value("ok").toBool(), qPrintable(made.value("error").toString() + error));
    }

    void checksOnTheHouseAndClickingAnIssue()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1300, 800);
        w.show();
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(m_house);
        QVERIFY(done.wait(60000));

        QAction* check = w.findChild<QAction*>(QStringLiteral("actionCheckModel"));
        QVERIFY(check);
        check->trigger(); // Model > Check model... opens the panel
        kimbim::ChecksPanel* panel = w.findChild<kimbim::ChecksPanel*>();
        QVERIFY(panel);
        QVERIFY(w.findChild<QMenu*>(QStringLiteral("panelsMenu"))->actions().size() >= 1);

        // A clash set (kept in the project settings): the house's floor slabs overlap the upper walls.
        QVERIFY(w.saveClashSet(QStringLiteral("Walls × slabs"),
            {{"a", QJsonObject{{"classes", QJsonArray{"IfcWall"}}}}, {"b", QJsonObject{{"classes", QJsonArray{"IfcSlab"}}}},
                {"mode", "hard"}, {"tolerance", 0.002}}));
        QCOMPARE(panel->clashSetNames(), QStringList{QStringLiteral("Walls × slabs")});
        QVERIFY(w.projectSettings().value("clash_sets").toObject().contains(QStringLiteral("Walls × slabs")));

        panel->setChecked(QStringLiteral("ids"), false); // no IDS files yet
        QCOMPARE(panel->checkedChecks(), (QStringList{"schema", "clash", "model", "rules"}));
        QSignalSpy asked(panel, &kimbim::ChecksPanel::runRequested);
        panel->findChild<QPushButton*>(QStringLiteral("runChecks"))->click(); // runs them, one worker each
        QCOMPARE(asked.count(), 1);
        QTreeWidget* results = panel->results();
        QCOMPARE(results->topLevelItemCount(), 4); // no rules yet: it says so
        QVERIFY2(results->topLevelItem(0)->text(0).contains(QStringLiteral("no issues")), qPrintable(results->topLevelItem(0)->text(0)));
        QVERIFY2(results->topLevelItem(2)->text(0).contains(QStringLiteral("no issues")), qPrintable(results->topLevelItem(2)->text(0)));
        QCOMPARE(panel->issueCount(), 8); // each floor slab overlaps the 4 exterior walls below it (they run 3 m up)
        QVERIFY(panel->issueText(0).contains(QStringLiteral("intersect")));

        // Clicking an issue selects both elements and zooms to them.
        const double zoom = w.viewport()->zoomPercent();
        const QStringList guids = panel->issueGuids(0);
        QCOMPARE(guids.size(), 2);
        QVERIFY(panel->activateIssue(0));
        QCOMPARE(sorted(w.selection()), sorted(guids));
        QCOMPARE(sorted(w.viewport()->selectedGuids()), sorted(guids));
        if (QGuiApplication::platformName() != QLatin1String("offscreen")) // no OpenGL window there: nothing to fit
            QVERIFY2(w.viewport()->zoomPercent() > zoom, qPrintable(QString::number(w.viewport()->zoomPercent())));
        QVERIFY(w.isDirty()); // the clash set is unsaved project work

        // IDS: the file's XML goes into the project settings; failures list their elements.
        const QString idsPath = m_tmp.filePath(QStringLiteral("office.ids"));
        QFile f(idsPath);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(idsText());
        f.close();
        QVERIFY(w.addIdsFile(idsPath));
        QCOMPARE(panel->idsFiles(), QStringList{QStringLiteral("office.ids")});
        QVERIFY(w.projectSettings().value("ids_files").toObject().value("office.ids").toString().contains("Office rules"));
        QVERIFY(w.runChecks({QStringLiteral("ids")}));
        QCOMPARE(results->topLevelItemCount(), 1);
        QVERIFY(panel->issueCount() >= 1); // the door has no Pset_DoorCommon.FireRating
        QVERIFY(panel->issueText(0).contains(QStringLiteral("IfcDoor")));
        const QString report = m_tmp.filePath(QStringLiteral("report.html"));
        QVERIFY(w.exportIdsReport(report));
        QVERIFY(QFile::exists(report));
        QVERIFY(w.removeIdsFile(QStringLiteral("office.ids")));
        QVERIFY(panel->idsFiles().isEmpty());
        QVERIFY(w.deleteClashSet(QStringLiteral("Walls × slabs")));
        QVERIFY(panel->clashSetNames().isEmpty());
    }

    void precommitChecksBlockAndRecord()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1300, 800);
        w.show();
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(m_house);
        QVERIFY(done.wait(60000));

        QTemporaryDir folder;
        QVERIFY(folder.isValid());
        QVERIFY(w.enableVersioning(folder.path()));
        QVERIFY(w.saveClashSet(QStringLiteral("Walls A- slabs"),
            {{"a", QJsonObject{{"classes", QJsonArray{"IfcWall"}}}},
                {"b", QJsonObject{{"classes", QJsonArray{"IfcSlab"}}}}, {"mode", "hard"}, {"tolerance", 0.002}}));
        const QJsonObject block{{"check", "clash"}, {"mode", "block"}};
        QVERIFY(w.setProjectSettings({{"precommit_checks", QJsonArray{block}}}));
        QVERIFY(!w.saveVersion(QStringLiteral("Blocked by the clash check"))); // the house's slabs overlap its walls

        // A warning check lets the save through, and its result is recorded with the version.
        const QJsonObject warn{{"check", "clash"}, {"mode", "warn"}};
        QVERIFY(w.setProjectSettings({{"precommit_checks", QJsonArray{warn}}}));
        QString error;
        const QJsonObject tree = kimbim::PythonEngine::instance().callJson("spatial_tree", {}, &error).object();
        QString guid;
        std::function<void(const QJsonObject&)> findWall = [&](const QJsonObject& node) {
            if (guid.isEmpty() && node.value("type").toString() == QLatin1String("IfcWall"))
                guid = node.value("guid").toString();
            for (const auto& child : node.value("children").toArray())
                findWall(child.toObject());
        };
        findWall(tree);
        QVERIFY2(!guid.isEmpty(), qPrintable(error));
        kimbim::PythonEngine::instance().callJson("set_name",
            {QString::fromUtf8(QJsonDocument(QJsonArray{guid}).toJson(QJsonDocument::Compact)), QStringLiteral("Renamed")},
            &error);
        QVERIFY(w.saveVersion(QStringLiteral("Checks recorded")));
        const QJsonObject recorded = kimbim::PythonEngine::instance().callJson("version_checks", {}, &error).object();
        QVERIFY2(recorded.value("ok").toBool(), qPrintable(recorded.value("error").toString()));
        const QJsonArray checks = recorded.value("checks").toArray();
        QCOMPARE(checks.size(), 1);
        QCOMPARE(checks[0].toObject().value("mode").toString(), QStringLiteral("warn"));
        QVERIFY(checks[0].toObject().value("failed").toBool());
        QVERIFY(checks[0].toObject().value("total").toInt() > 0);
    }

    void rulesAndTheCheckWhileDrawing()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1500, 950);
        w.show();
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(m_house);
        QVERIFY(done.wait(60000));
        kimbim::ChecksPanel* panel = w.checksPanel();
        auto* live = w.findChild<QToolButton*>(QStringLiteral("liveIssues"));
        auto* list = panel->findChild<QTreeWidget*>(QStringLiteral("projectRules"));
        QVERIFY(live && list && live->isHidden());

        const QJsonObject width{{"source", "quantity"}, {"name", "width"}};
        const QJsonObject doors{{"subject", "doors"}, {"field", width}, {"op", "gte"}, {"value", 1.2}, {"reference", "Art. 7"}};
        emit panel->saveRuleRequested(QStringLiteral("Doors"), doors, QString());
        QCOMPARE(panel->ruleNames(), QStringList{QStringLiteral("Doors")});
        QCOMPARE(list->topLevelItem(0)->text(0), QStringLiteral("Doors: Doors · Width at least %1 m").arg(QLocale().toString(1.2)));
        QVERIFY(w.runChecks({QStringLiteral("rules")}));
        QVERIFY(panel->issueCount() >= 2);
        QVERIFY(panel->issueText(0).contains(QStringLiteral("Art. 7")));
        const QStringList door = panel->issueGuids(0);
        QCOMPARE(door.size(), 1);

        // An edit of that door: a moment later the status bar says what is wrong with it, and only with it.
        w.showIssue(door);
        QVERIFY(w.applyName(QStringLiteral("Front")));
        QTRY_COMPARE_WITH_TIMEOUT(w.liveIssueCount(), 1, 10000);
        QVERIFY(!live->isHidden());
        QVERIFY2(live->text().startsWith(QStringLiteral("1 · ")), qPrintable(live->text()));
        live->click();
        QCOMPARE(panel->issueCount(), 1);
        QCOMPARE(panel->issueGuids(0), door);
        if (qEnvironmentVariableIsSet("SHOT")) {
            QTest::qWait(400);
            w.grab().save(qEnvironmentVariable("SHOT") + QStringLiteral("/rules.png"));
        }

        // The tick turns the rule off; its finding goes with the next check, and the list on show follows.
        list->topLevelItem(0)->setCheckState(0, Qt::Unchecked);
        QTRY_VERIFY(!w.projectSettings().value("check_rules").toObject().value("Doors").toObject().value("enabled").toBool(true));
        QTRY_COMPARE_WITH_TIMEOUT(w.liveIssueCount(), 0, 10000);
        QVERIFY(live->isHidden());
        QCOMPARE(panel->issueCount(), 0);
        w.findChild<QAction*>(QStringLiteral("actionUndo"))->trigger();
        QCOMPARE(list->topLevelItem(0)->checkState(0), Qt::Checked);
        // Rules an agent read in a regulation wait under its name; a tick approves one, or all of them.
        const QJsonObject proposed{{"name", "Front doors"}, {"subject", "doors"}, {"field", width}, {"op", "gte"}, {"value", 1},
            {"reference", "Art. 8"}, {"quote", "El ancho no será menor de 1 metro."}};
        QJsonObject other = proposed;
        other["name"] = "All doors";
        QVERIFY(w.editRules("propose_rules", {QStringLiteral("Code"), QStringLiteral("code.pdf"),
            QString::fromUtf8(QJsonDocument(QJsonArray{proposed, other}).toJson(QJsonDocument::Compact))}));
        QCOMPARE(list->topLevelItemCount(), 2);
        QTreeWidgetItem* set = list->topLevelItem(0)->childCount() ? list->topLevelItem(0) : list->topLevelItem(1);
        QCOMPARE(set->text(0), QStringLiteral("Code"));
        QCOMPARE(set->checkState(0), Qt::Unchecked);
        QVERIFY(set->child(0)->toolTip(0).contains(QStringLiteral("menor de 1 metro")));
        if (qEnvironmentVariableIsSet("SHOT"))
            panel->grab().save(qEnvironmentVariable("SHOT") + QStringLiteral("/proposed.png"));
        set->child(0)->setCheckState(0, Qt::Checked);
        QTRY_VERIFY(!w.projectSettings().value("check_rules").toObject().value("All doors").toObject().contains("proposed"));
        set = list->topLevelItem(0)->childCount() ? list->topLevelItem(0) : list->topLevelItem(1);
        QCOMPARE(set->checkState(0), Qt::PartiallyChecked);
        set->setCheckState(0, Qt::Checked);
        QTRY_VERIFY(!w.projectSettings().value("check_rules").toObject().value("Front doors").toObject().contains("proposed"));
        emit panel->rulesChangeRequested(panel->ruleNames(), QStringLiteral("delete"));
        QVERIFY(panel->ruleNames().isEmpty());
    }

    void theRuleDialog()
    {
        using kimbim::RuleDialog;
        QString error;
        const QJsonArray subjects = kimbim::PythonEngine::instance().callJson("rule_choices", {}, &error).object().value("subjects").toArray();
        QVERIFY2(!subjects.isEmpty(), qPrintable(error));
        RuleDialog d(subjects, {"IfcWall", "IfcCovering"});
        QVERIFY(d.rule().isEmpty()); // no limit yet
        const QJsonObject name{{"field", QJsonObject{{"source", "attribute"}, {"name", "LongName"}}}, {"op", "contains"}, {"value", "Bed"}};
        QJsonObject rule{{"subject", "rooms"}, {"when", QJsonArray{name}}, {"field", QJsonObject{{"source", "measure"}, {"name", "narrowest"}}},
            {"op", "gte"}, {"value", 2.5}, {"severity", "warning"}, {"reference", "Art. 5"}, {"enabled", false},
            {"count", QJsonObject{{"op", "gte"}, {"value", 1}, {"per", "dwelling"}}},
            {"set", "Code"}, {"source", "code.pdf"}, {"quote", "2,5 metros"}, {"proposed", true}};
        d.setRule(QStringLiteral("Bedrooms"), rule);
        QCOMPARE(d.rule(), rule);
        QCOMPARE(d.name(), QStringLiteral("Bedrooms"));
        if (qEnvironmentVariableIsSet("SHOT")) {
            d.show();
            QTest::qWait(300);
            d.grab().save(qEnvironmentVariable("SHOT") + QStringLiteral("/rule.png"));
        }
        // The whole building has its own measures and no conditions.
        auto* subject = d.findChild<QComboBox*>(QStringLiteral("ruleSubject"));
        subject->setCurrentIndex(subject->findData(QStringLiteral("building")));
        QCOMPARE(d.rule().value("subject").toString(), QStringLiteral("building"));
        QVERIFY(d.rule().value("when").toArray().isEmpty());
        QVERIFY(!d.rule().contains("count")); // nor does it count
        QVERIFY(RuleDialog::ruleText(rule, subjects).contains(QStringLiteral("at least 1 in each dwelling")));
        auto* per = d.findChild<QComboBox*>(QStringLiteral("rulePer"));
        QCOMPARE(per->findData(QStringLiteral("dwelling")), -1); // only rooms are in a dwelling
        // A typed class and a typed property; a number and a text.
        const QJsonObject fire{{"source", "property"}, {"pset", "Pset_CoveringCommon"}, {"name", "FireRating"}};
        rule = {{"subject", QJsonObject{{"classes", QJsonArray{"IfcCovering"}}}}, {"when", QJsonArray()}, {"field", fire}, {"op", "eq"},
            {"value", "EI 60"}, {"severity", "error"}, {"reference", ""}, {"enabled", true}};
        RuleDialog other(subjects, {"IfcWall"});
        other.setRule(QStringLiteral("Fire"), rule);
        QCOMPARE(other.rule(), rule);
        rule["op"] = "gte";
        rule["value"] = 1.5;
        other.setRule(QStringLiteral("Fire"), rule);
        QCOMPARE(other.rule(), rule);
        auto* value = other.findChild<QLineEdit*>(QStringLiteral("ruleValue"));
        value->setText(QStringLiteral("1,5")); // a decimal comma
        QCOMPARE(other.rule().value("value").toDouble(), 1.5);
        value->setText(QStringLiteral("wide"));
        QVERIFY(other.rule().isEmpty());
    }

    // D433: the rooms of a dwelling, for the rules that count in each one.
    void roomsGoInADwelling()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.show();
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(m_house);
        QVERIFY(done.wait(60000));
        QString error;
        auto call = [&error](const char* fn, const QStringList& args) {
            return kimbim::PythonEngine::instance().callJson(fn, args, &error).object();
        };
        QStringList rooms;
        for (const auto& s : call("storeys", {}).value("storeys").toArray())
            for (const auto& r : call("rooms", {s.toObject().value("guid").toString()}).value("rooms").toArray())
                rooms << r.toObject().value("guid").toString();
        QVERIFY(!rooms.isEmpty());
        w.setSelection(rooms);
        w.dwellingCommand(QStringLiteral("101"));
        QJsonArray zones = call("zones", {}).value("zones").toArray();
        QCOMPARE(zones.size(), 1);
        QCOMPARE(zones.at(0).toObject().value("name").toString(), QStringLiteral("101"));
        QCOMPARE(zones.at(0).toObject().value("members").toArray().size(), rooms.size());
        w.findChild<QAction*>(QStringLiteral("actionDwelling"))->trigger(); // without a name: out of it
        QVERIFY(call("zones", {}).value("zones").toArray().isEmpty());
        w.findChild<QAction*>(QStringLiteral("actionUndo"))->trigger();
        QCOMPARE(call("zones", {}).value("zones").toArray().size(), 1);
    }

    void clashSetSides()
    {
        using kimbim::ClashSetDialog;
        QCOMPARE(ClashSetDialog::parseSide(QStringLiteral("IfcWall, ifcSlab")),
            (QJsonObject{{"classes", QJsonArray{"IfcWall", "IfcSlab"}}}));
        const QJsonObject criteria{{"criteria", "Fire walls"}};
        QCOMPARE(ClashSetDialog::parseSide(ClashSetDialog::sideText(criteria)), criteria);
        const QJsonObject set{{"selection_set", "Core"}};
        QCOMPARE(ClashSetDialog::parseSide(ClashSetDialog::sideText(set)), set);
        QVERIFY(ClashSetDialog::parseSide(QStringLiteral("walls")).isEmpty());
        ClashSetDialog d({"IfcWall", "IfcSlab"}, {"Fire walls"}, {});
        d.setSet(QStringLiteral("x"), {{"a", criteria}, {"mode", "clearance"}, {"clearance", 0.1}});
        QCOMPARE(d.set().value("a").toObject(), criteria);
        QVERIFY(!d.set().contains("b")); // A against itself
        QCOMPARE(d.set().value("mode").toString(), QStringLiteral("clearance"));
        QCOMPARE(d.set().value("clearance").toDouble(), 0.1);
    }

private:
    QTemporaryDir m_tmp;
    QString m_house;
};

QTEST_MAIN(TestChecks)
#include "test_checks.moc"

namespace {

const char* idsText()
{
    return R"(<?xml version="1.0" encoding="UTF-8"?>
<ids xmlns="http://standards.buildingsmart.org/IDS" xmlns:xs="http://www.w3.org/2001/XMLSchema"
     xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <info><title>Office rules</title></info>
  <specifications>
    <specification name="Doors have a fire rating" ifcVersion="IFC4">
      <applicability minOccurs="0" maxOccurs="unbounded"><entity><name><simpleValue>IFCDOOR</simpleValue></name></entity></applicability>
      <requirements>
        <property dataType="IFCLABEL"><propertySet><simpleValue>Pset_DoorCommon</simpleValue></propertySet>
          <baseName><simpleValue>FireRating</simpleValue></baseName></property>
      </requirements>
    </specification>
    <specification name="Walls have a name" ifcVersion="IFC4">
      <applicability minOccurs="1" maxOccurs="unbounded"><entity><name><simpleValue>IFCWALL</simpleValue></name></entity></applicability>
      <requirements><attribute><name><simpleValue>Name</simpleValue></name></attribute></requirements>
    </specification>
  </specifications>
</ids>
)";
}

} // namespace
