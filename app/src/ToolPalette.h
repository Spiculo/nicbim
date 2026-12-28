// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QList>
#include <QStringList>
#include <QVector>
#include <QWidget>

class QAction;
class QActionGroup;
class QGridLayout;
class QMenu;
class QScrollArea;
class QToolButton;

namespace kimbim {

// The toolbar on the left (D71, D90, D407): one button per tool, in the user's choice and order, in a
// grid whose column count follows the width (one column of icons by default). Every tool it can show is
// registered in a group (3D, Plane, View, Edit, MEP); setTools says which are shown. A button dragged
// over another takes its place. Three looks from the context menu: icons only (default), icons and
// labels, a one-column list. The actions stay the window's (shortcuts, menus).
class ToolPalette : public QWidget {
    Q_OBJECT
public:
    enum class Mode { Icons, IconsAndLabels, List };

    explicit ToolPalette(QWidget* parent = nullptr);
    void addGroup(const QString& id, const QList<QAction*>& actions);
    QStringList groups() const;
    QList<QAction*> actions(const QString& id) const;
    QList<QAction*> allActions() const; // of every group, in order

    // The tools shown, by action name, in order. A name that no group has is kept but not shown.
    void setTools(const QStringList& names);
    QStringList tools() const { return m_tools; }
    QList<QToolButton*> buttons() const { return m_buttons; }
    QToolButton* buttonFor(const QAction* action) const; // nullptr when the tool isn't shown

    void setMode(Mode mode);
    Mode mode() const { return m_mode; }
    int columns() const { return m_columns; }
    QMenu* contextMenu() const { return m_menu; } // the looks; the window adds its own entries
    QSize minimumSizeHint() const override;

    static QString modeKey(Mode mode);               // "icons", "labels", "list"
    static Mode modeFromKey(const QString& key);     // anything else: icons only
    // The icon a tool without one gets: "actionSlabOpeningTool" -> "tool-slab-opening" (:/icons/<name>.svg).
    static QString iconName(const QAction* action);

signals:
    void modeChanged(kimbim::ToolPalette::Mode mode);
    void toolsChanged(const QStringList& names);
    void used(); // a button was clicked

protected:
    bool eventFilter(QObject* watched, QEvent* event) override;
    void contextMenuEvent(QContextMenuEvent* event) override;

private:
    struct Group {
        QString id;
        QList<QAction*> actions;
    };
    QAction* find(const QString& name) const;
    void rebuild();
    void relayout(bool force = false);
    void styleButton(QToolButton* b) const;
    bool dragButton(QToolButton* b, QEvent* event); // true: the event was a drag's
    void moveButton(int from, int to);

    QVector<Group> m_groups;
    QStringList m_tools;
    QList<QToolButton*> m_buttons;
    QWidget* m_body;
    QGridLayout* m_grid;
    QScrollArea* m_scroll;
    QMenu* m_menu;
    QAction* m_remove; // the context menu's "Remove <tool>"
    QActionGroup* m_looks;
    Mode m_mode = Mode::Icons;
    int m_columns = 0;
    QToolButton* m_pressed = nullptr;
    bool m_dragging = false;
};

} // namespace kimbim
