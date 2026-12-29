// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QByteArray>
#include <QList>
#include <QObject>
#include <QPointer>
#include <QSet>
#include <QStringList>

class QAction;
class QMainWindow;
class QMenu;
class QWidget;
namespace ads {
class CDockManager;
class CDockWidget;
class CDockAreaWidget;
}

namespace kimbim {

// The main window's docking (D71, Qt Advanced Docking System): center views as tabs that can be
// dragged out to their own windows and docked back, tabbed panels on the right, tools on the left,
// and the layout saved and restored.
class DockLayout : public QObject {
    Q_OBJECT
public:
    // Where a new view opens (D72: the "new_views" preference).
    enum class Placement { AfterCurrent, Floating };

    explicit DockLayout(QMainWindow* window);
    ads::CDockManager* manager() const { return m_manager; }

    // Center views (3D, plans, drawings, sheets), keyed ("3d", "plan:<guid>", "<drawing guid>", "sheet:A01").
    ads::CDockWidget* addView(const QString& key, const QString& title, QWidget* widget, bool closable,
        Placement placement = Placement::AfterCurrent);
    // D153: another view in a new area to the right of `referenceKey` (side-by-side split).
    ads::CDockWidget* addViewBeside(const QString& key, const QString& title, QWidget* widget, bool closable,
        const QString& referenceKey);
    QWidget* view(const QString& key) const;     // nullptr if none
    QString keyOf(const QWidget* widget) const;  // "" if none
    QStringList viewKeys() const;                // in creation order
    void setTitle(const QString& key, const QString& title);
    void removeView(const QString& key);         // deletes the dock and its widget
    void raise(const QString& key);              // makes it current (emits currentChanged)
    QString current() const;                     // key of the current center view

    // Side areas: panels on the right (tabbed), the tool palette on the left.
    ads::CDockWidget* addPanel(const QString& key, const QString& title, QWidget* widget);
    // Under the center views, for a panel that needs width (D411). It hides like the others.
    ads::CDockWidget* addBottom(const QString& key, const QString& title, QWidget* widget);
    ads::CDockWidget* addLeft(const QString& key, const QString& title, QWidget* widget);
    void dockLeft(); // D407: the tools back to the left edge, from wherever they are
    // D90: panel tabs show their icon (:/icons/panel-<key>.svg) and, only when current, their title; the
    // panel area's title bar has a Panels button with this menu (every panel, the rare ones included).
    void setPanelsMenu(QMenu* menu);
    static void styleArea(ads::CDockAreaWidget* area); // that button, and a grip for the lone palette
    void raisePanel(const QString& key);         // shows it even when auto-hidden or floating
    bool isPanelShown(const QString& key) const;
    // The side columns' widths (pixels); the center views get the rest (the point of D71: room).
    void setSideWidths(int left, int right);
    QList<int> splitterSizes() const; // the root splitter's sizes (tests, diagnostics)
    // D92: pin a side panel as a permanent tab (no close button, cannot be hidden).
    void setPanelPinned(const QString& key, bool pinned);
    bool isPanelPinned(const QString& key) const { return m_pinned.contains(key); }

    // Layout memory.
    QByteArray saveLayout() const;
    void captureDefault();                       // the layout to fall back to
    bool restoreLayout(const QByteArray& state); // false (and the default applied) if unusable
    /// Remove view docks a restored layout recreated without a widget (plans, drawings, sheets): ADS
    /// saves their layout but not the viewport, so they would open as empty areas.
    void dropStaleViews();
    // True when the current layout fits real screens (a corrupt state can ask for a multi-gigabyte
    // window: the Qt backing store then fails to allocate and the app crashes).
    bool layoutIsSane() const;

signals:
    void currentChanged(const QString& key);
    void sideWidthsChanged(int left, int right); // D92: the panels' widths were set (tests, diagnostics)
    void closeRequested(const QString& key);

private:
    ads::CDockWidget* makeDock(const QString& key, const QString& title, QWidget* widget);
    static void tightenTab(ads::CDockWidget* dock);
    bool onSomeScreen() const;
    // The docked area that holds one of `keys` (nullptr: none).
    ads::CDockAreaWidget* areaOf(const QStringList& keys, const ads::CDockWidget* except = nullptr) const;
    void fitTools();
    void keepSideWidths();

    ads::CDockManager* m_manager;
    QPointer<ads::CDockAreaWidget> m_center, m_panels;
    QPointer<ads::CDockWidget> m_leftDock; // the tools
    int m_leftWidth = 40, m_rightWidth = 280;
    QStringList m_views;
    QStringList m_panelKeys;
    QStringList m_bottomKeys;
    QSet<QString> m_pinned; // D92: panels that stay visible as permanent tabs
    QPointer<QMenu> m_panelsMenu;
    QString m_current;
    QByteArray m_default;
};

} // namespace kimbim
