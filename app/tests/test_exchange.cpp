// SPDX-License-Identifier: GPL-3.0-or-later
// D414: an IFC file that comes back from another program: its changes in the dialog, and the ticked ones in the model.
#include <QAction>
#include <QJsonDocument>
#include <QLabel>
#include <QLineEdit>
#include <QPushButton>
#include <QSettings>
#include <QSignalSpy>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTimer>
#include <QTreeWidget>
#include <QtTest>

#include "ExchangeDialog.h"
#include "MainWindow.h"
#include "PythonEngine.h"

using kimbim::ExchangeDialog;

namespace {

QJsonObject call(const char* fn, const QStringList& args = {})
{
    QString error;
    const QJsonObject r = kimbim::PythonEngine::instance().callJson(fn, args, &error).object();
    if (!r.value("ok").toBool(true))
        qWarning("%s: %s %s", fn, qPrintable(r.value("error").toString()), qPrintable(error));
    return r;
}

QStringList ofClass(const QJsonObject& node, const QString& type)
{
    QStringList out;
    if (node.value("type").toString() == type)
        out << node.value("guid").toString();
    for (const auto& c : node.value("children").toArray())
        out += ofClass(c.toObject(), type);
    return out;
}

QString list(const QStringList& l)
{
    return QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(l)).toJson(QJsonDocument::Compact));
}

} // namespace

class TestExchange : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;

private slots:
    void initTestCase()
    {
        QStandardPaths::setTestModeEnabled(true);
        QCoreApplication::setOrganizationName(QStringLiteral("NicBimTest"));
        QCoreApplication::setApplicationName(QStringLiteral("test_exchange"));
        QString error;
        QVERIFY2(kimbim::PythonEngine::instance().start(&error), qPrintable(error));
        QVERIFY(call("_write_sample_house", {m_tmp.filePath("house.ifc")}).value("ok").toBool());
    }
    void cleanupTestCase() { QSettings().clear(); }

    void aReturnedFileIsReviewedAndMerged()
    {
        kimbim::MainWindow w(nullptr, /*quiet=*/true);
        w.resize(1300, 800);
        w.show();
        QSignalSpy done(&w, &kimbim::MainWindow::loadFinished);
        w.openFile(m_tmp.filePath("house.ifc"));
        QVERIFY(done.wait(60000));

        // The file goes out; "the other program" moves one door and takes another away; ours is as it was.
        const QString sent = m_tmp.filePath("sent.ifc"), back = m_tmp.filePath("back.ifc");
        QVERIFY(call("ifc_export", {sent}).value("ok").toBool());
        w.rememberSentFile(sent);
        const QStringList columns = ofClass(call("spatial_tree"), QStringLiteral("IfcColumn"));
        const QStringList doors = ofClass(call("spatial_tree"), QStringLiteral("IfcDoor"));
        QVERIFY(!columns.isEmpty() && doors.size() >= 2);
        QVERIFY(call("move_elements", {list({columns[0]}), "0.5", "0.25"}).value("ok").toBool());
        QVERIFY(call("delete_elements", {list({doors[0]})}).value("ok").toBool());
        QVERIFY(call("ifc_export", {back}).value("ok").toBool());
        call("undo");
        call("undo");
        QCOMPARE(ofClass(call("spatial_tree"), QStringLiteral("IfcDoor")).size(), doors.size());

        bool seen = false;
        QTimer watch;
        watch.setInterval(100);
        connect(&watch, &QTimer::timeout, this, [&] {
            auto* d = qobject_cast<ExchangeDialog*>(QApplication::activeModalWidget());
            if (!d || seen)
                return;
            seen = true;
            QCOMPARE(QFileInfo(d->sent()), QFileInfo(sent)); // the exported file, remembered
            QTreeWidget* t = d->changes();
            QCOMPARE(t->topLevelItemCount(), 2); // moved, missing
            QVERIFY(t->topLevelItem(0)->text(0).startsWith(QStringLiteral("Moved (1)")));
            QCOMPARE(d->chosen().size(), 2);
            t->setCurrentItem(t->topLevelItem(0)->child(0));
            if (qEnvironmentVariableIsSet("SHOT")) {
                QTest::qWait(300);
                d->grab().save(qEnvironmentVariable("SHOT") + QStringLiteral("/exchange.png"));
            }
            t->topLevelItem(1)->setCheckState(0, Qt::Unchecked); // the whole kind
            QCOMPARE(d->chosen().size(), 1);
            QVERIFY(d->applyButton()->text().contains(QLatin1Char('1')));
            d->applyButton()->click();
        });
        watch.start();
        QVERIFY(w.reviewReturnedFile(back));
        watch.stop();
        QVERIFY(seen);
        QCOMPARE(w.selection(), QStringList{columns[0]}); // the row showed it
        QCOMPARE(ofClass(call("spatial_tree"), QStringLiteral("IfcDoor")).size(), doors.size());
        const QJsonObject again = w.reviewReturned(back, sent);
        QCOMPARE(again.value("total").toInt(), 1); // only the door is left
        QVERIFY(w.isDirty());
        w.findChild<QAction*>(QStringLiteral("actionUndo"))->trigger();
        QCOMPARE(w.reviewReturned(back, sent).value("total").toInt(), 2);
    }

    void conflictsAndBlockedChanges()
    {
        const QJsonObject review{{"ok", true}, {"program", "Autodesk Revit 2026"}, {"identity", 0.995}, {"total", 3},
            {"notes", QJsonArray{"the file has another origin"}}, {"changes", QJsonArray{
                QJsonObject{{"id", 0}, {"kind", "moved"}, {"guid", "a"}, {"label", "IfcWall A"}, {"on", false}, {"conflict", true}, {"detail", "moved 1 m"}},
                QJsonObject{{"id", 1}, {"kind", "shape"}, {"guid", "b"}, {"label", "IfcStair B"}, {"on", false}, {"blocked", "made of parts"}},
                QJsonObject{{"id", 2}, {"kind", "properties"}, {"guid", "c"}, {"label", "IfcDoor C"}, {"on", true}}}}};
        QString asked;
        ExchangeDialog d(review, QStringLiteral("/tmp/back.ifc"), QString(), [&](const QString& sent) {
            asked = sent;
            return QJsonObject{{"ok", false}, {"error", "the sent file is not of this project"}};
        });
        QCOMPARE(d.chosen(), QJsonArray{2});
        QTreeWidget* t = d.changes();
        QVERIFY(t->topLevelItem(0)->child(0)->text(2).startsWith(QStringLiteral("Changed here too")));
        t->topLevelItem(0)->child(0)->setCheckState(0, Qt::Checked);
        t->topLevelItem(1)->setCheckState(0, Qt::Checked); // a blocked change can't be chosen
        QCOMPARE(d.chosen(), (QJsonArray{0, 2}));
        QVERIFY(d.findChild<QLabel*>(QStringLiteral("exchangeSummary"))->text().contains(QStringLiteral("Revit 2026")));
        d.setSent(QStringLiteral("/tmp/other.ifc"));
        QCOMPARE(asked, QStringLiteral("/tmp/other.ifc"));
        QVERIFY(!d.applyButton()->isEnabled());
    }
};

QTEST_MAIN(TestExchange)
#include "test_exchange.moc"
