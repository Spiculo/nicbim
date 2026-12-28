// SPDX-License-Identifier: GPL-3.0-or-later
// D390: the agent's app.* tools. They read and change the user's shortcuts and preferences, which belong
// to the app and not to the project, so the app answers them itself, and every change waits for the user's
// confirmation here. There is no setting that skips it.
#include <QAction>
#include <QJsonArray>
#include <QJsonDocument>
#include <QMessageBox>
#include <QPushButton>

#include "MainWindow.h"
#include "ShortcutsDialog.h"
#include "StatusStrip.h"

namespace kimbim {

namespace {

QJsonObject refused(const QString& code, const QString& hint = {})
{
    return {{"ok", false}, {"code", code}, {"hint", hint}};
}

QJsonObject answered(const QJsonObject& result)
{
    return {{"ok", true}, {"result", result}};
}

QString plain(QString text)
{
    return text.remove(QLatin1Char('&')).trimmed();
}

QString nativeKeys(const QList<QKeySequence>& keys)
{
    return keys.isEmpty() ? QStringLiteral("—") : QKeySequence::listToString(keys, QKeySequence::NativeText);
}

QString shown(const QJsonValue& v)
{
    if (v.isString())
        return v.toString().isEmpty() ? QStringLiteral("—") : v.toString();
    if (v.isArray() || v.isObject())
        return QString::fromUtf8(QJsonDocument(QJsonArray{v}).toJson(QJsonDocument::Compact)).mid(1).chopped(1);
    return v.toVariant().toString();
}

bool matches(const QJsonObject& row, const QString& search)
{
    if (search.isEmpty())
        return true;
    for (const QJsonValue& v : row)
        if (shown(v).contains(search, Qt::CaseInsensitive))
            return true;
    return false;
}

QJsonArray filtered(const QJsonArray& rows, const QString& search)
{
    QJsonArray out;
    for (const QJsonValue& row : rows)
        if (matches(row.toObject(), search))
            out.append(row);
    return out;
}

} // namespace

bool MainWindow::confirmAgentChange(const QString& title, const QString& question, const QStringList& lines)
{
    if (m_agentConfirm)
        return m_agentConfirm(title, lines);
    if (m_quiet)
        return false; // nobody to ask: nothing changes
    QMessageBox box(QMessageBox::Question, title, question, QMessageBox::NoButton, this);
    box.setInformativeText(lines.join(QLatin1Char('\n')));
    box.setTextFormat(Qt::PlainText); // the lines hold values an agent wrote
    QPushButton* allow = box.addButton(tr("Change"), QMessageBox::AcceptRole);
    box.setDefaultButton(box.addButton(QMessageBox::Cancel));
    box.exec();
    return box.clickedButton() == allow;
}

QJsonObject MainWindow::agentAppRequest(const QString& tool, const QJsonObject& args)
{
    const QString search = args.value("search").toString().trimmed();
    if (tool == QLatin1String("app.shortcuts"))
        return answered({{"shortcuts", filtered(shortcutsJson(this), search)}});
    if (tool == QLatin1String("app.preferences"))
        return answered({{"preferences", filtered(m_prefs.listed(), search)}});
    if (tool == QLatin1String("app.set_shortcuts"))
        return agentSetShortcuts(args.value("changes").toArray());
    if (tool == QLatin1String("app.set_preferences"))
        return agentSetPreferences(args.value("changes").toObject());
    return refused(QStringLiteral("unknown_tool"));
}

QJsonObject MainWindow::agentSetShortcuts(const QJsonArray& changes)
{
    struct Change {
        QAction* action;
        QString mode; // "set", "clear" or "default"
        QKeySequence keys;
    };
    QList<Change> todo;
    QStringList lines;
    const QList<ShortcutEntry> entries = collectShortcuts(this, true);
    QHash<QString, QString> given; // keys -> command: one batch must not give the same keys twice
    for (const QJsonValue& v : changes) {
        const QString command = v.toObject().value("command").toString().trimmed();
        const QString text = v.toObject().value("keys").toString().trimmed();
        QList<QAction*> found;
        for (const ShortcutEntry& e : entries)
            if (e.action->objectName() == command)
                found = {e.action};
        if (found.isEmpty())
            for (const ShortcutEntry& e : entries)
                if (!e.action->objectName().isEmpty() && e.command.compare(command, Qt::CaseInsensitive) == 0)
                    found.append(e.action);
        if (found.size() != 1)
            return refused(QStringLiteral("bad_input"), found.isEmpty()
                    ? QStringLiteral("no command \"%1\": app.shortcuts lists them").arg(command)
                    : QStringLiteral("several commands are called \"%1\": give the command id").arg(command));
        QAction* action = found.first();
        const QString name = plain(action->text());
        if (text.isEmpty()) {
            todo.append({action, QStringLiteral("clear"), {}});
            lines << tr("%1: %2 → no shortcut").arg(name, nativeKeys(action->shortcuts()));
            continue;
        }
        if (text.compare(QLatin1String("default"), Qt::CaseInsensitive) == 0) {
            todo.append({action, QStringLiteral("default"), {}});
            lines << tr("%1: %2 → built-in shortcut").arg(name, nativeKeys(action->shortcuts()));
            continue;
        }
        const QKeySequence keys = QKeySequence::fromString(text, QKeySequence::PortableText);
        if (keys.isEmpty() || keys[0].key() == Qt::Key_unknown)
            return refused(QStringLiteral("bad_input"), QStringLiteral("\"%1\" is not a key").arg(text));
        const QString portable = keys.toString(QKeySequence::PortableText);
        if (given.contains(portable))
            return refused(QStringLiteral("bad_input"), QStringLiteral("%1 is given twice").arg(portable));
        given.insert(portable, action->objectName());
        todo.append({action, QStringLiteral("set"), keys});
        lines << tr("%1: %2 → %3").arg(name, nativeKeys(action->shortcuts()), keys.toString(QKeySequence::NativeText));
        for (const QAction* other : shortcutConflicts(this, action, keys))
            lines << tr("%1 loses %2").arg(plain(other->text()), keys.toString(QKeySequence::NativeText));
    }
    if (todo.isEmpty())
        return refused(QStringLiteral("bad_input"), QStringLiteral("no changes given"));
    if (!confirmAgentChange(tr("Change shortcuts"), tr("The assistant wants to change these shortcuts:"), lines))
        return refused(QStringLiteral("declined"));
    // Clears and resets first, so keys they free (or take back) are settled before the new ones.
    for (const Change& c : todo)
        if (c.mode == QLatin1String("clear"))
            clearShortcut(c.action);
        else if (c.mode == QLatin1String("default"))
            resetShortcutOverride(c.action);
    for (const Change& c : todo)
        if (c.mode == QLatin1String("set"))
            takeShortcut(this, c.action, c.keys);
    m_status->showMessage(tr("%n shortcut(s) changed", nullptr, int(todo.size())));
    QJsonArray now;
    for (const QJsonValue& row : shortcutsJson(this))
        for (const Change& c : todo)
            if (row.toObject().value("command").toString() == c.action->objectName())
                now.append(row);
    return answered({{"shortcuts", now}});
}

QJsonObject MainWindow::agentSetPreferences(const QJsonObject& changes)
{
    QStringList lines;
    bool sensitive = false;
    QJsonObject todo;
    for (auto it = changes.begin(); it != changes.end(); ++it) {
        const QString why = Preferences::refusal(it.key(), it.value());
        if (!why.isEmpty())
            return refused(QStringLiteral("bad_input"), why);
        if (m_prefs.value(it.key()) == it.value())
            continue;
        todo.insert(it.key(), it.value());
        lines << QStringLiteral("%1: %2 → %3").arg(it.key(), shown(m_prefs.value(it.key())), shown(it.value()));
        sensitive = sensitive || Preferences::isSensitive(it.key());
    }
    if (todo.isEmpty())
        return answered({{"changed", QJsonArray()}});
    if (sensitive)
        lines << QString() << tr("This decides which code runs or where your data is sent.");
    if (!confirmAgentChange(tr("Change preferences"), tr("The assistant wants to change these preferences:"), lines))
        return refused(QStringLiteral("declined"));
    for (auto it = todo.begin(); it != todo.end(); ++it)
        m_prefs.setValue(it.key(), it.value());
    applyPreferences();
    m_status->showMessage(tr("%n preference(s) changed", nullptr, int(todo.size())));
    QJsonObject result{{"changed", QJsonArray::fromStringList(todo.keys())}};
    if (todo.contains("language"))
        result.insert("restart_needed", true); // the language is read when the app starts
    return answered(result);
}

} // namespace kimbim
