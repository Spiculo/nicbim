// SPDX-License-Identifier: GPL-3.0-or-later
// D71, D407: the left toolbar and its dialog, the tool options strip and the bottom bar.
#include <QAction>
#include <QComboBox>
#include <QLayout>
#include <QLineEdit>
#include <QMenu>
#include <QSignalSpy>
#include <QKeySequenceEdit>
#include <QSettings>
#include <QTemporaryDir>
#include <QToolButton>
#include <QTreeWidget>
#include <QtTest>

#include "Preferences.h"
#include "ShortcutsDialog.h"
#include "StatusStrip.h"
#include "ToolOptionsBar.h"
#include "ToolPalette.h"
#include "ToolbarDialog.h"

class TestToolPalette : public QObject {
    Q_OBJECT
private slots:
    void initTestCase() // the user's own shortcuts stay out of it
    {
        QVERIFY(m_settings.isValid());
        QSettings::setDefaultFormat(QSettings::IniFormat);
        QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, m_settings.path());
    }

    // D407: the toolbar shows the chosen tools in their order, whatever group they are registered in.
    void showsTheChosenToolsInOrder()
    {
        kimbim::ToolPalette p;
        QAction wall("Wall"), slab("Slab"), text("Text"), duct("Duct");
        wall.setObjectName("actionWallTool");
        slab.setObjectName("actionSlabTool");
        text.setObjectName("actionTextTool");
        duct.setObjectName("actionDuct");
        p.addGroup("3d", {&wall, &slab});
        p.addGroup("plane", {&text});
        QVERIFY(p.buttons().isEmpty());
        QSignalSpy changed(&p, &kimbim::ToolPalette::toolsChanged);
        p.setTools({"actionTextTool", "actionDuct", "actionWallTool", "actionTextTool"});
        QCOMPARE(changed.count(), 1);
        QCOMPARE(p.buttons().size(), 2); // Duct isn't registered yet
        QCOMPARE(p.buttons().at(0)->defaultAction(), &text);
        QCOMPARE(p.buttons().at(1)->defaultAction(), &wall);
        QVERIFY(!p.buttonFor(&slab));
        p.addGroup("mep", {&duct}); // the engineering menu adds its tools later
        QCOMPARE(p.buttons().size(), 3);
        QCOMPARE(p.buttons().at(1)->defaultAction(), &duct);
        QCOMPARE(p.groups(), QStringList({"3d", "plane", "mep"}));
        QCOMPARE(p.allActions(), QList<QAction*>({&wall, &slab, &text, &duct}));
        p.setTools({});
        QVERIFY(p.buttons().isEmpty());
    }

    // D90/D407: a grid whose columns follow the width; every tool gets an icon; three looks.
    void columnsFollowTheWidthAndLooks()
    {
        kimbim::ToolPalette p;
        QAction angle("Angle dimension"), text("Text"), odd("Odd");
        angle.setObjectName("actionAngleDimensionTool");
        text.setObjectName("actionTextTool");
        odd.setObjectName("actionNoSuchIconTool");
        p.addGroup("plane", {&angle, &text, &odd});
        p.setTools({"actionAngleDimensionTool", "actionTextTool", "actionNoSuchIconTool"});
        QCOMPARE(kimbim::ToolPalette::iconName(&angle), QString("tool-angle-dimension"));
        for (qreal dpr : {1.0, 1.25, 2.0}) {
            const QPixmap pm = text.icon().pixmap(QSize(16, 16), dpr);
            QVERIFY(!pm.isNull());
            QCOMPARE(pm.width(), qRound(16 * dpr));
            QImage img = pm.toImage();
            bool inked = false;
            for (int y = 0; y < img.height() && !inked; ++y)
                for (int x = 0; x < img.width() && !inked; ++x)
                    inked = qAlpha(img.pixel(x, y)) > 0;
            QVERIFY(inked);
        }
        QCOMPARE(p.mode(), kimbim::ToolPalette::Mode::Icons);
        p.resize(p.minimumSizeHint().width(), 600);
        p.show();
        QCoreApplication::processEvents();
        QCOMPARE(p.columns(), 1); // the default: one column of icons
        for (QToolButton* b : p.buttons())
            QCOMPARE(b->toolButtonStyle(), Qt::ToolButtonIconOnly);
        p.resize(200, 600);
        QCoreApplication::processEvents();
        QVERIFY(p.columns() >= 5);
        p.setMode(kimbim::ToolPalette::Mode::IconsAndLabels);
        QCOMPARE(p.columns(), 2);
        p.setMode(kimbim::ToolPalette::Mode::List);
        QCOMPARE(p.columns(), 1);
        QCOMPARE(kimbim::ToolPalette::modeFromKey(kimbim::ToolPalette::modeKey(p.mode())), p.mode());
    }

    // D407: a button dragged over another takes its place, and that drag is not a click.
    void buttonsReorderByDragging()
    {
        kimbim::ToolPalette p;
        QAction a("A"), b("B"), c("C");
        a.setObjectName("a");
        b.setObjectName("b");
        c.setObjectName("c");
        p.addGroup("3d", {&a, &b, &c});
        p.setTools({"a", "unknown", "b", "c"});
        p.resize(p.minimumSizeHint().width(), 300);
        p.show();
        QCoreApplication::processEvents();
        QSignalSpy changed(&p, &kimbim::ToolPalette::toolsChanged);
        QSignalSpy triggered(&a, &QAction::triggered);
        QToolButton* first = p.buttonFor(&a);
        QToolButton* last = p.buttonFor(&c);
        const QPoint target = first->mapFromGlobal(last->mapToGlobal(last->rect().center()));
        QTest::mousePress(first, Qt::LeftButton, {}, first->rect().center());
        QMouseEvent move(QEvent::MouseMove, target, first->mapToGlobal(target), Qt::NoButton, Qt::LeftButton, Qt::NoModifier);
        QApplication::sendEvent(first, &move);
        QTest::mouseRelease(first, Qt::LeftButton, {}, first->rect().center());
        QCOMPARE(p.tools(), QStringList({"b", "unknown", "c", "a"})); // a name this build lacks keeps its place
        QCOMPARE(changed.count(), 1);
        QCOMPARE(triggered.count(), 0);
        QTest::mouseClick(first, Qt::LeftButton);
        QCOMPARE(triggered.count(), 1);
    }

    // D407: the dialog shows, hides and reorders tools, and sets their shortcuts, at once.
    void theDialogCustomizesTheToolbar()
    {
        QWidget window;
        auto action = [&window](const char* name, const char* text, const QKeySequence& keys) {
            auto* a = new QAction(QString::fromLatin1(text), &window);
            a->setObjectName(QLatin1String(name));
            a->setShortcut(keys);
            return a;
        };
        QAction* wall = action("actionWallTool", "&Wall", Qt::Key_W);
        QAction* split = action("actionSplitTool", "Spli&t", QKeySequence("Shift+S"));
        QAction* roof = action("actionRoofTool", "Roo&f", QKeySequence("Shift+R"));
        QAction* other = action("actionOther", "Other", QKeySequence("Y"));
        kimbim::applyShortcutOverrides(&window);
        kimbim::ToolPalette p;
        p.addGroup("3d", {wall, split, roof});
        p.setTools({"actionSplitTool", "actionWallTool"});
        kimbim::ToolbarDialog d(&p, &window);
        QTreeWidget* t = d.table();
        QCOMPARE(t->topLevelItemCount(), 3);
        QCOMPARE(t->topLevelItem(0)->text(0), QString("Split")); // the shown ones first, in order
        QCOMPARE(t->topLevelItem(2)->checkState(0), Qt::Unchecked);
        t->topLevelItem(2)->setCheckState(0, Qt::Checked);
        QCOMPARE(p.tools(), QStringList({"actionSplitTool", "actionWallTool", "actionRoofTool"}));
        t->topLevelItem(0)->setCheckState(0, Qt::Unchecked);
        QCOMPARE(p.tools(), QStringList({"actionWallTool", "actionRoofTool"}));

        // New keys typed in the row's own editor.
        d.show();
        t->editItem(t->topLevelItem(1), 1);
        auto* edit = t->findChild<QKeySequenceEdit*>(QStringLiteral("toolShortcutEditor"));
        QVERIFY(edit);
        QTest::keyClick(edit, Qt::Key_9);
        QTRY_COMPARE(wall->shortcut(), QKeySequence("9"));
        QCOMPARE(t->topLevelItem(1)->text(1), QString("9"));
        d.setShortcut(wall, {});
        QVERIFY(wall->shortcuts().isEmpty());

        kimbim::takeShortcut(&window, other, QKeySequence("W")); // the wall's own key, given away
        d.resetAll();
        QCOMPARE(wall->shortcut(), QKeySequence("W"));
        QVERIFY(!other->shortcuts().contains(QKeySequence("W")));
        QCOMPARE(p.tools(), kimbim::Preferences::defaultToolbar());
        QCOMPARE(t->topLevelItem(0)->text(0), QString("Wall"));
    }

    void optionsStripShowsOnlyWithAToolAndAField()
    {
        kimbim::ToolOptionsBar bar;
        auto* height = new QLineEdit;
        bar.addField(height);
        bar.show();
        bar.setActive(false);
        QVERIFY(bar.isHidden());
        bar.setActive(true);
        QVERIFY(!bar.isHidden());
        height->hide();
        bar.setActive(true);
        QVERIFY(bar.isHidden()); // nothing to show
    }

    void statusStripShowsLayersZoomSelectionAndMessages()
    {
        kimbim::StatusStrip s;
        QSignalSpy active(&s, &kimbim::StatusStrip::activeLayerRequested);
        QSignalSpy visible(&s, &kimbim::StatusStrip::layerVisibilityToggled);
        s.setLayers({"A-WALL", "A-DOOR", "A-ANNO"}, "A-WALL", {"A-ANNO"});
        QCOMPARE(s.layersText(), QString("2/3"));
        auto* combo = s.findChild<QComboBox*>(QStringLiteral("activeLayer"));
        QCOMPARE(combo->currentText(), QString("A-WALL"));
        emit combo->activated(combo->findText("A-DOOR"));
        QCOMPARE(active.count(), 1);
        QCOMPARE(active.first().first().toString(), QString("A-DOOR"));
        QAction* anno = s.findChild<QToolButton*>(QStringLiteral("visibleLayers"))->menu()->actions().at(2);
        QVERIFY(!anno->isChecked());
        anno->setChecked(true);
        QCOMPARE(visible.count(), 1);
        s.setZoom(150.0);
        QCOMPARE(s.zoomText(), QString("150%"));
        s.setZoom(-1);
        QCOMPARE(s.zoomText(), QString());
        s.setSelection("2 walls");
        QCOMPARE(s.selectionText(), QString("2 walls"));
        s.showMessage("Wall: click the start point");
        QCOMPARE(s.message(), QString("Wall: click the start point"));
        s.clearMessage();
        QVERIFY(s.message().isEmpty());
        auto* pen = s.findChild<QToolButton*>(QStringLiteral("penButton"));
        QVERIFY(pen->isEnabled()); // D73: the current pen
        QSignalSpy requested(&s, &kimbim::StatusStrip::penRequested);
        s.setPen(26, Qt::red, 0.5);
        QVERIFY(pen->text().startsWith(QStringLiteral("26")));
        pen->click();
        QCOMPARE(requested.count(), 1);
    }

private:
    QTemporaryDir m_settings;
};

QTEST_MAIN(TestToolPalette)
#include "test_tool_palette.moc"
