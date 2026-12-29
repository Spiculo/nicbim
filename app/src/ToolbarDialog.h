// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QDialog>

class QAction;
class QKeySequence;
class QLineEdit;
class QTreeWidget;
class QTreeWidgetItem;

namespace kimbim {

class ToolPalette;

// D407: which tools the left toolbar shows, their order and their shortcuts, in one list: a checked row
// is shown, a dragged row moves, a click on the shortcut takes new keys. Every change applies at once.
class ToolbarDialog : public QDialog {
    Q_OBJECT
public:
    // `window` owns the commands (the shortcuts are unique in it).
    ToolbarDialog(ToolPalette* palette, QWidget* window);

    QTreeWidget* table() const { return m_table; }
    void setShortcut(QAction* action, const QKeySequence& keys); // empty: none
    void resetAll();                                             // without asking

private:
    void populate();
    void apply(); // the rows to the toolbar
    void refreshKeys();
    void filter(const QString& text);
    static QAction* actionOf(const QTreeWidgetItem* item);

    ToolPalette* m_palette;
    QWidget* m_window;
    QLineEdit* m_search;
    QTreeWidget* m_table;
};

} // namespace kimbim
