// SPDX-License-Identifier: GPL-3.0-or-later
#include <QLabel>
#include <QMainWindow>
#include <QSignalSpy>
#include <QtTest>

#include <DockManager.h>
#include <DockWidget.h>
#include <DockWidgetTab.h>
#include <ElidingLabel.h>
#include <QApplication>
#include <DockAreaWidget.h>
#include <DockContainerWidget.h>

#include <cmath>

#include "DockLayout.h"

class TestDockLayout : public QObject {
    Q_OBJECT
private slots:
    // D92: a panel can be pinned as a permanent tab: no close button, cannot be hidden.
    void panelsCanBePinnedAsPermanentTabs()
    {
        QMainWindow w;
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        layout.addPanel("tree", "Model", new QLabel);
        auto* dock = layout.manager()->findDockWidget("tree");
        QVERIFY(dock->features().testFlag(ads::CDockWidget::DockWidgetClosable));
        layout.setPanelPinned("tree", true);
        QVERIFY(layout.isPanelPinned("tree"));
        QVERIFY(!dock->features().testFlag(ads::CDockWidget::DockWidgetClosable));
        QVERIFY(!dock->toggleViewAction()->isEnabled());
        layout.setPanelPinned("tree", false);
        QVERIFY(!layout.isPanelPinned("tree"));
        QVERIFY(dock->features().testFlag(ads::CDockWidget::DockWidgetClosable));
        QVERIFY(dock->toggleViewAction()->isEnabled());
    }

    void viewsAreKeyedTabsInTheCenter()
    {
        QMainWindow w;
        kimbim::DockLayout layout(&w);
        auto* model = new QLabel("3D");
        layout.addView("3d", "3D", model, false);
        layout.addView("plan:L1", "Level 1 plan", new QLabel("plan"), true);
        QCOMPARE(layout.viewKeys(), QStringList({"3d", "plan:L1"}));
        QCOMPARE(layout.view("3d"), model);
        QCOMPARE(layout.keyOf(model), QString("3d"));
        QSignalSpy current(&layout, &kimbim::DockLayout::currentChanged);
        layout.raise("plan:L1");
        QCOMPARE(layout.current(), QString("plan:L1"));
        QCOMPARE(current.count(), 1);
        layout.setTitle("plan:L1", "Planta 1");
        QCOMPARE(layout.manager()->findDockWidget("plan:L1")->windowTitle(), QString("Planta 1"));
    }

    void the3DViewCannotBeClosedOthersAsk()
    {
        QMainWindow w;
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        layout.addView("D1", "Section 1", new QLabel, true);
        QVERIFY(!layout.manager()->findDockWidget("3d")->features().testFlag(ads::CDockWidget::DockWidgetClosable));
        QSignalSpy close(&layout, &kimbim::DockLayout::closeRequested);
        layout.manager()->findDockWidget("D1")->requestCloseDockWidget(); // what the tab's x does
        QCOMPARE(close.count(), 1);
        QCOMPARE(close.first().first().toString(), QString("D1"));
        QVERIFY(layout.view("D1")); // the app decides; nothing is closed behind its back
        layout.removeView("D1");
        QVERIFY(!layout.view("D1"));
        QCOMPARE(layout.viewKeys(), QStringList({"3d"}));
    }

    void panelsAreTabbedOnTheRightAndCanBeRaised()
    {
        QMainWindow w;
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        layout.addPanel("tree", "Model", new QLabel);
        layout.addPanel("properties", "Properties", new QLabel);
        layout.raisePanel("tree");
        QVERIFY(layout.isPanelShown("tree"));
        QVERIFY(!layout.isPanelShown("properties"));
        layout.raisePanel("properties");
        QVERIFY(layout.isPanelShown("properties"));
        QCOMPARE(layout.manager()->findDockWidget("tree")->dockAreaWidget(),
                 layout.manager()->findDockWidget("properties")->dockAreaWidget()); // one tabbed area
    }

    // Owner's screen (dark palette): ADS draws inactive tab titles in palette(dark), unreadable there.
    void inactiveTabTitlesAreReadableOnADarkPalette()
    {
        const QPalette before = QApplication::palette();
        QPalette dark;
        dark.setColor(QPalette::Window, QColor(32, 32, 32));
        dark.setColor(QPalette::WindowText, QColor(230, 230, 230));
        dark.setColor(QPalette::Dark, QColor(20, 20, 20));
        dark.setColor(QPalette::PlaceholderText, QColor(160, 160, 160));
        QApplication::setPalette(dark);
        {
            QMainWindow w;
            kimbim::DockLayout layout(&w);
            layout.addView("3d", "3D", new QLabel, false);
            layout.addPanel("tree", "Model", new QLabel);
            layout.addPanel("properties", "Properties", new QLabel);
            layout.raisePanel("tree");
            w.show();
            QCoreApplication::processEvents();
            auto* title = layout.manager()->findDockWidget("properties")->tabWidget()->findChild<ads::CElidingLabel*>();
            QVERIFY(title);
            title->ensurePolished();
            const QColor text = title->palette().color(QPalette::WindowText);
            QVERIFY2(text.lightnessF() - 0.125 > 0.35, qPrintable(text.name())); // well above the dark background
        }
        QApplication::setPalette(before);
    }

    void layoutRoundTripsAndFallsBack()
    {
        QMainWindow w;
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        layout.addPanel("tree", "Model", new QLabel);
        layout.captureDefault();
        const QByteArray state = layout.saveLayout();
        QVERIFY(!state.isEmpty());
        QVERIFY(layout.restoreLayout(state));
        QVERIFY(!layout.restoreLayout(QByteArray("not a layout"))); // falls back to the default
        QVERIFY(layout.view("3d"));
    }

    // D407: the cleanup after a restore (D258) deleted the tool palette at every start.
    void theToolsSurviveARestoredLayout()
    {
        QMainWindow w;
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        layout.addPanel("tree", "Model", new QLabel);
        layout.addLeft("tools", "Tools", new QLabel);
        QVERIFY(layout.restoreLayout(layout.saveLayout()));
        layout.dropStaleViews();
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
        ads::CDockWidget* tools = layout.manager()->findDockWidget("tools");
        QVERIFY(tools);
        QVERIFY(!tools->isClosed());
    }

    // D407: a layout saved while the palette was missing brings it back; one saved with it hidden doesn't.
    void aLayoutWithoutTheToolsPutsThemOnTheLeft()
    {
        QByteArray without;
        {
            QMainWindow w;
            kimbim::DockLayout layout(&w);
            layout.addView("3d", "3D", new QLabel, false);
            layout.addPanel("tree", "Model", new QLabel);
            without = layout.saveLayout();
        }
        QMainWindow w;
        w.resize(1200, 800);
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        layout.addPanel("tree", "Model", new QLabel);
        layout.addLeft("tools", "Tools", new QLabel);
        layout.setSideWidths(40, 280);
        w.show();
        QCoreApplication::processEvents();
        QVERIFY(layout.restoreLayout(without));
        QCoreApplication::processEvents();
        ads::CDockWidget* tools = layout.manager()->findDockWidget("tools");
        QVERIFY(tools && tools->dockAreaWidget() && !tools->isClosed() && !tools->isFloating());
        auto left = [&](const char* key) {
            QWidget* area = layout.manager()->findDockWidget(key)->dockAreaWidget();
            return area->mapTo(&w, QPoint(0, 0)).x();
        };
        QVERIFY(left("tools") < left("3d"));
        QVERIFY2(tools->dockAreaWidget()->width() <= 80, qPrintable(QString::number(tools->dockAreaWidget()->width())));

        // Dropped on another side it takes one column or one row, not a third of the window.
        for (const auto side : {ads::RightDockWidgetArea, ads::TopDockWidgetArea}) {
            tools->setFloating();
            QCoreApplication::processEvents();
            QVERIFY(tools->isFloating());
            layout.manager()->addDockWidget(side, tools);
            emit tools->topLevelChanged(false); // what a drop emits
            QCoreApplication::processEvents();
            const QSize size = tools->dockAreaWidget()->size();
            const int thickness = side == ads::TopDockWidgetArea ? size.height() : size.width();
            QVERIFY2(thickness <= 80, qPrintable(QString::number(thickness)));
        }
        layout.dockLeft();
        QCoreApplication::processEvents();
        QVERIFY(left("tools") < left("3d"));

        tools->toggleView(false); // hidden by the user: stays hidden
        const QByteArray hidden = layout.saveLayout();
        tools->toggleView(true);
        QVERIFY(layout.restoreLayout(hidden));
        QVERIFY(tools->isClosed());
    }

    // D407: the same at a start, where the layout is restored before the window is shown: one column with
    // its grip, and the panels keep the width they were saved with.
    void aLayoutWithoutTheToolsIsRepairedBeforeTheWindowShows()
    {
        QByteArray without;
        {
            QMainWindow w;
            w.resize(1500, 800);
            kimbim::DockLayout layout(&w);
            layout.addView("3d", "3D", new QLabel, false);
            layout.addPanel("tree", "Model", new QLabel);
            layout.setSideWidths(40, 306);
            w.show();
            QCoreApplication::processEvents();
            without = layout.saveLayout();
        }
        QMainWindow w;
        w.resize(1280, 800);
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        layout.addPanel("tree", "Model", new QLabel);
        layout.addLeft("tools", "Tools", new QLabel);
        layout.setSideWidths(40, 280);
        layout.captureDefault();
        QVERIFY(layout.restoreLayout(without));
        w.resize(1500, 800); // the saved geometry comes after the layout
        w.show();
        QCoreApplication::processEvents();
        ads::CDockAreaWidget* tools = layout.manager()->findDockWidget("tools")->dockAreaWidget();
        const int panels = layout.manager()->findDockWidget("tree")->dockAreaWidget()->width();
        QVERIFY2(tools->width() <= 60, qPrintable(QString::number(tools->width())));
        QVERIFY2(std::abs(panels - 306) <= 25, qPrintable(QString::number(panels)));
        const QWidget* grip = layout.manager()->findDockWidget("tools")->tabWidget();
        QVERIFY(grip->isVisible());
        QVERIFY2(grip->height() >= 12 && grip->width() >= 16,
            qPrintable(QStringLiteral("%1x%2").arg(grip->width()).arg(grip->height())));
    }

    // D407: a first start restores the default layout before the window has its size.
    void theDefaultLayoutKeepsTheSideWidths()
    {
        QMainWindow w;
        w.resize(1400, 800);
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        layout.addPanel("tree", "Model", new QLabel);
        layout.addLeft("tools", "Tools", new QLabel);
        layout.setSideWidths(40, 280);
        layout.captureDefault();
        QVERIFY(!layout.restoreLayout({}));
        w.show();
        QCoreApplication::processEvents();
        const int tools = layout.manager()->findDockWidget("tools")->dockAreaWidget()->width();
        const int panels = layout.manager()->findDockWidget("tree")->dockAreaWidget()->width();
        QVERIFY2(tools <= 60, qPrintable(QString::number(tools)));
        QVERIFY2(std::abs(panels - 280) <= 20, qPrintable(QString::number(panels)));
    }

    void aNewViewOpensRightAfterTheCurrentTab()
    {
        QMainWindow w;
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        layout.addView("plan:A", "A", new QLabel, true); // after 3D (current): 3d, plan:A
        layout.addView("D1", "Section", new QLabel, true); // after 3D still: 3d, D1, plan:A
        layout.raise("D1");
        layout.addView("plan:B", "B", new QLabel, true); // after D1, not at the end
        ads::CDockAreaWidget* area = layout.manager()->findDockWidget("3d")->dockAreaWidget();
        QStringList order;
        for (int i = 0; i < area->dockWidgetsCount(); ++i)
            order << area->dockWidget(i)->objectName();
        QCOMPARE(order, QStringList({"3d", "D1", "plan:B", "plan:A"}));
    }

    void aNewViewCanOpenAsAFreeWindow()
    {
        QMainWindow w;
        w.resize(1000, 800);
        kimbim::DockLayout layout(&w);
        layout.addView("3d", "3D", new QLabel, false);
        ads::CDockWidget* dock = layout.addView("S1", "Sheet", new QLabel, true, kimbim::DockLayout::Placement::Floating);
        QVERIFY(dock->isFloating());
        QCOMPARE(layout.view("S1") != nullptr, true);
        QVERIFY(std::abs(dock->dockContainer()->window()->width() - 700) <= 50);
    }
};

QTEST_MAIN(TestDockLayout)
#include "test_dock_layout.moc"
