// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QDialog>
#include <QJsonArray>
#include <QJsonObject>
#include <QKeySequence>
#include <QList>
#include <QString>

class QAction;
class QLineEdit;
class QPushButton;
class QTreeWidget;

namespace kimbim {

// One row of the keyboard reference: where the command lives, what it does and its keys.
struct ShortcutEntry {
    QString group;
    QString command;
    QString keys;
    QAction* action = nullptr;
};

// Every visible command of `window` that has a shortcut, grouped by menu (tool actions under
// "Tools"). `withoutKeys` also lists the commands that have no shortcut yet and can take one (they
// need an objectName to be saved): what the dialog and the agent show (D390).
QList<ShortcutEntry> collectShortcuts(QWidget* window, bool withoutKeys = false);

// Apply saved rebindings (QSettings "shortcuts/<objectName>") and remember the built-in sequences
// as the reset target. Call once after the menus and tools exist.
void applyShortcutOverrides(QWidget* window);

// Rebind one command and persist it; an empty sequence restores the built-in one.
void setShortcutOverride(QAction* action, const QKeySequence& keys);
void resetShortcutOverride(QAction* action);

// D390: leave a command without a shortcut (persisted), and restore every built-in shortcut.
void clearShortcut(QAction* action);
void resetAllShortcuts(QWidget* window);
// The other commands of `window` that use `keys`, and giving `keys` to `action` by taking them from those.
QList<QAction*> shortcutConflicts(QWidget* window, const QAction* action, const QKeySequence& keys);
void takeShortcut(QWidget* window, QAction* action, const QKeySequence& keys);
// D407: the built-in shortcuts of some commands back, taken from the commands that got them since.
void resetShortcuts(QWidget* window, const QList<QAction*>& actions);

// The user's changes as a file ({"format": "nicbim-shortcuts/1", "shortcuts": {objectName: [keys]}}), and
// applying one: every command not in it goes back to its built-in shortcut. Returns why it was refused.
QJsonObject exportShortcuts(QWidget* window);
QString importShortcuts(QWidget* window, const QJsonObject& file);

// Every command for the agent: {command (objectName), name, group, keys, default, changed}.
QJsonArray shortcutsJson(QWidget* window);

class ShortcutsDialog : public QDialog {
    Q_OBJECT
public:
    explicit ShortcutsDialog(QWidget* parent = nullptr);

    QLineEdit* search() const { return m_search; }
    QTreeWidget* table() const { return m_table; }

    // Gives `keys` to `action`, asking first when another command of `window` has them. False: refused.
    static bool assign(QWidget* asker, QWidget* window, QAction* action, const QKeySequence& keys);

private:
    void populate(); // the table again, keeping the selected command and the search
    void filter(const QString& text);
    void refreshButtons();
    void changeSelected();
    void clearSelected();
    void resetSelected();
    void resetAll();
    void exportFile();
    void importFile();
    QAction* selectedAction() const;

    QLineEdit* m_search = nullptr;
    QTreeWidget* m_table = nullptr;
    QPushButton* m_change = nullptr;
    QPushButton* m_clear = nullptr;
    QPushButton* m_reset = nullptr;
};

} // namespace kimbim
