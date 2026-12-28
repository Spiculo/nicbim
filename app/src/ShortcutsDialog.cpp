// SPDX-License-Identifier: GPL-3.0-or-later
#include "ShortcutsDialog.h"

#include <QAction>
#include <QCoreApplication>
#include <QDialogButtonBox>
#include <QFile>
#include <QFileDialog>
#include <QHeaderView>
#include <QHBoxLayout>
#include <QJsonDocument>
#include <QKeySequenceEdit>
#include <QLineEdit>
#include <QMenu>
#include <QMenuBar>
#include <QMessageBox>
#include <QPushButton>
#include <QSaveFile>
#include <QSet>
#include <QSettings>
#include <QTreeWidget>
#include <QVBoxLayout>

#include <algorithm>

namespace kimbim {

namespace {

constexpr const char* CONTEXT = "kimbim::ShortcutsDialog";
constexpr const char* DEFAULTS = "kimbimDefaultShortcuts";
constexpr const char* FORMAT = "nicbim-shortcuts/1";
const QString NONE = QStringLiteral("none"); // saved for a command the user left without a shortcut

QString cleaned(QString text)
{
    text.remove(QLatin1Char('&'));
    return text.trimmed();
}

QString actionId(QAction* action)
{
    return action ? action->objectName() : QString();
}

void walkMenu(QMenu* menu, const QString& group, QHash<QAction*, QString>* out)
{
    for (QAction* action : menu->actions()) {
        if (action->isSeparator())
            continue;
        if (QMenu* sub = action->menu())
            walkMenu(sub, group, out);
        else
            out->insert(action, group);
    }
}

QStringList groupsInOrder(QWidget* window, QHash<QAction*, QString>* menuGroup)
{
    QStringList order;
    QMenuBar* bar = window->findChild<QMenuBar*>(QStringLiteral("menuBar"));
    if (!bar)
        bar = window->findChild<QMenuBar*>();
    if (!bar)
        return order;
    for (QAction* top : bar->actions()) {
        QMenu* menu = top->menu();
        if (!menu)
            continue;
        const QString group = cleaned(menu->title());
        if (group.isEmpty())
            continue;
        if (!order.contains(group))
            order.append(group);
        walkMenu(menu, group, menuGroup);
    }
    return order;
}

QStringList portable(const QList<QKeySequence>& sequences)
{
    QStringList text;
    for (const QKeySequence& sequence : sequences)
        text.append(sequence.toString(QKeySequence::PortableText));
    return text;
}

QList<QKeySequence> fromPortable(const QStringList& text)
{
    QList<QKeySequence> sequences;
    for (const QString& one : text) {
        const QKeySequence sequence = QKeySequence::fromString(one, QKeySequence::PortableText);
        if (!sequence.isEmpty())
            sequences.append(sequence);
    }
    return sequences;
}

void rememberDefaults(QAction* action)
{
    if (!action->property(DEFAULTS).isValid())
        action->setProperty(DEFAULTS, portable(action->shortcuts()));
}

// Set and persist a command's sequences: nothing is saved for the built-in ones, NONE for no keys.
void storeShortcuts(QAction* action, const QList<QKeySequence>& keys)
{
    rememberDefaults(action);
    action->setShortcuts(keys);
    const QString id = actionId(action);
    if (id.isEmpty())
        return;
    const QString setting = QStringLiteral("shortcuts/") + id;
    if (portable(keys) == action->property(DEFAULTS).toStringList())
        QSettings().remove(setting);
    else
        QSettings().setValue(setting, keys.isEmpty() ? NONE : QKeySequence::listToString(keys, QKeySequence::PortableText));
}

} // namespace

QList<ShortcutEntry> collectShortcuts(QWidget* window, bool withoutKeys)
{
    QList<ShortcutEntry> entries;
    if (!window)
        return entries;

    QHash<QAction*, QString> menuGroup;
    QStringList order = groupsInOrder(window, &menuGroup);

    // The tools carry their own group: several are in the Model menu as well as the palette, and
    // "W" belongs with the other tools, not with a menu command.
    const QString tools = QCoreApplication::translate(CONTEXT, "Tools");
    const QString other = QCoreApplication::translate(CONTEXT, "Other");
    order.append(tools);
    order.append(other);

    QSet<QString> seen;
    for (QAction* action : window->findChildren<QAction*>()) {
        if (action->isSeparator() || action->menu())
            continue;
        if (action->shortcuts().isEmpty() && (!withoutKeys || actionId(action).isEmpty()))
            continue;
        const QString command = cleaned(action->text());
        if (command.isEmpty())
            continue;
        QString group = menuGroup.value(action);
        if (action->objectName().endsWith(QLatin1String("Tool")))
            group = tools;
        if (group.isEmpty())
            group = other;

        QStringList keys;
        for (const QKeySequence& sequence : action->shortcuts())
            keys.append(sequence.toString(QKeySequence::NativeText));
        const QString keyText = keys.join(QStringLiteral(", "));
        const QString identity = group + QChar(0x1f) + command + QChar(0x1f) + keyText;
        if (seen.contains(identity))
            continue;
        seen.insert(identity);
        entries.append({group, command, keyText, action});
    }

    std::stable_sort(entries.begin(), entries.end(), [&order](const ShortcutEntry& a, const ShortcutEntry& b) {
        const int ga = order.indexOf(a.group);
        const int gb = order.indexOf(b.group);
        if (ga != gb)
            return ga < gb;
        return QString::localeAwareCompare(a.command, b.command) < 0;
    });
    return entries;
}

void applyShortcutOverrides(QWidget* window)
{
    if (!window)
        return;
    QSettings settings;
    for (QAction* action : window->findChildren<QAction*>()) {
        rememberDefaults(action);
        const QString id = actionId(action);
        if (id.isEmpty())
            continue;
        const QString saved = settings.value(QStringLiteral("shortcuts/") + id).toString();
        if (saved.isEmpty())
            continue;
        if (saved == NONE) {
            action->setShortcuts(QList<QKeySequence>());
            continue;
        }
        const QList<QKeySequence> keys = QKeySequence::listFromString(saved, QKeySequence::PortableText);
        if (!keys.isEmpty() && !keys.first().isEmpty())
            action->setShortcuts(keys);
    }
}

void setShortcutOverride(QAction* action, const QKeySequence& keys)
{
    if (!action)
        return;
    if (keys.isEmpty())
        resetShortcutOverride(action);
    else
        storeShortcuts(action, {keys});
}

void resetShortcutOverride(QAction* action)
{
    if (!action)
        return;
    rememberDefaults(action);
    storeShortcuts(action, fromPortable(action->property(DEFAULTS).toStringList()));
}

void clearShortcut(QAction* action)
{
    if (action)
        storeShortcuts(action, {});
}

void resetAllShortcuts(QWidget* window)
{
    if (!window)
        return;
    for (QAction* action : window->findChildren<QAction*>())
        if (!actionId(action).isEmpty() && action->property(DEFAULTS).isValid())
            resetShortcutOverride(action);
}

QList<QAction*> shortcutConflicts(QWidget* window, const QAction* action, const QKeySequence& keys)
{
    QList<QAction*> out;
    if (!window || keys.isEmpty())
        return out;
    for (QAction* other : window->findChildren<QAction*>())
        if (other != action && other->shortcuts().contains(keys))
            out.append(other);
    return out;
}

void takeShortcut(QWidget* window, QAction* action, const QKeySequence& keys)
{
    if (!action || keys.isEmpty())
        return;
    for (QAction* other : shortcutConflicts(window, action, keys)) {
        QList<QKeySequence> left = other->shortcuts();
        left.removeAll(keys);
        storeShortcuts(other, left);
    }
    storeShortcuts(action, {keys});
}

void resetShortcuts(QWidget* window, const QList<QAction*>& actions)
{
    for (QAction* action : actions)
        resetShortcutOverride(action);
    for (QAction* action : actions)
        for (const QKeySequence& one : action->shortcuts())
            for (QAction* other : shortcutConflicts(window, action, one))
                if (!actions.contains(other)) { // it was given these keys since
                    QList<QKeySequence> left = other->shortcuts();
                    left.removeAll(one);
                    storeShortcuts(other, left);
                }
}

QJsonObject exportShortcuts(QWidget* window)
{
    QJsonObject changed;
    if (window)
        for (QAction* action : window->findChildren<QAction*>()) {
            const QString id = actionId(action);
            if (id.isEmpty() || !action->property(DEFAULTS).isValid())
                continue;
            const QStringList keys = portable(action->shortcuts());
            if (keys != action->property(DEFAULTS).toStringList())
                changed.insert(id, QJsonArray::fromStringList(keys));
        }
    return {{"format", QLatin1String(FORMAT)}, {"shortcuts", changed}};
}

QString importShortcuts(QWidget* window, const QJsonObject& file)
{
    if (!window || file.value("format").toString() != QLatin1String(FORMAT) || !file.value("shortcuts").isObject())
        return QCoreApplication::translate(CONTEXT, "This is not a NicBim shortcuts file.");
    // Read everything before changing anything: a bad file leaves the shortcuts as they are.
    const QJsonObject wanted = file.value("shortcuts").toObject();
    QHash<QString, QList<QKeySequence>> parsed;
    for (auto it = wanted.begin(); it != wanted.end(); ++it) {
        QList<QKeySequence> keys;
        for (const QJsonValue& v : it.value().toArray()) {
            const QKeySequence one = QKeySequence::fromString(v.toString(), QKeySequence::PortableText);
            if (one.isEmpty() || one[0].key() == Qt::Key_unknown)
                return QCoreApplication::translate(CONTEXT, "\"%1\" is not a key.").arg(v.toString());
            keys.append(one);
        }
        parsed.insert(it.key(), keys);
    }
    resetAllShortcuts(window);
    for (QAction* action : window->findChildren<QAction*>()) {
        const auto it = parsed.constFind(actionId(action));
        if (it == parsed.constEnd() || actionId(action).isEmpty())
            continue;
        for (const QKeySequence& one : *it) // the file wins over a built-in shortcut with the same keys
            for (QAction* other : shortcutConflicts(window, action, one))
                if (!parsed.contains(actionId(other))) {
                    QList<QKeySequence> left = other->shortcuts();
                    left.removeAll(one);
                    storeShortcuts(other, left);
                }
        storeShortcuts(action, *it);
    }
    return {};
}

QJsonArray shortcutsJson(QWidget* window)
{
    QJsonArray out;
    for (const ShortcutEntry& e : collectShortcuts(window, true)) {
        const QString id = actionId(e.action);
        if (id.isEmpty())
            continue;
        rememberDefaults(e.action);
        const QStringList keys = portable(e.action->shortcuts());
        const QStringList builtIn = e.action->property(DEFAULTS).toStringList();
        out.append(QJsonObject{{"command", id}, {"name", e.command}, {"group", e.group},
            {"keys", QJsonArray::fromStringList(keys)}, {"default", QJsonArray::fromStringList(builtIn)},
            {"changed", keys != builtIn}});
    }
    return out;
}

ShortcutsDialog::ShortcutsDialog(QWidget* parent)
    : QDialog(parent)
{
    setObjectName(QStringLiteral("shortcutsDialog"));
    setWindowTitle(tr("Keyboard shortcuts"));
    resize(720, 580);

    auto* layout = new QVBoxLayout(this);
    m_search = new QLineEdit(this);
    m_search->setObjectName(QStringLiteral("shortcutsSearch"));
    m_search->setClearButtonEnabled(true);
    m_search->setPlaceholderText(tr("Search commands or keys"));
    layout->addWidget(m_search);

    m_table = new QTreeWidget(this);
    m_table->setObjectName(QStringLiteral("shortcutsTable"));
    m_table->setColumnCount(2);
    m_table->setHeaderLabels({tr("Command"), tr("Shortcut")});
    m_table->setRootIsDecorated(true);
    m_table->setAlternatingRowColors(true);
    m_table->setUniformRowHeights(true);
    m_table->header()->setSectionResizeMode(0, QHeaderView::Stretch);
    m_table->header()->setSectionResizeMode(1, QHeaderView::ResizeToContents);
    layout->addWidget(m_table, 1);

    auto* buttonsRow = new QHBoxLayout;
    m_change = new QPushButton(tr("Change..."), this);
    m_change->setObjectName(QStringLiteral("shortcutsChange"));
    m_change->setEnabled(false);
    m_clear = new QPushButton(tr("Clear"), this);
    m_clear->setObjectName(QStringLiteral("shortcutsClear"));
    m_clear->setEnabled(false);
    m_reset = new QPushButton(tr("Reset"), this);
    m_reset->setObjectName(QStringLiteral("shortcutsReset"));
    m_reset->setEnabled(false);
    auto* resetAllButton = new QPushButton(tr("Reset all..."), this);
    resetAllButton->setObjectName(QStringLiteral("shortcutsResetAll"));
    auto* importButton = new QPushButton(tr("Import..."), this);
    importButton->setObjectName(QStringLiteral("shortcutsImport"));
    auto* exportButton = new QPushButton(tr("Export..."), this);
    exportButton->setObjectName(QStringLiteral("shortcutsExport"));
    buttonsRow->addWidget(m_change);
    buttonsRow->addWidget(m_clear);
    buttonsRow->addWidget(m_reset);
    buttonsRow->addStretch(1);
    buttonsRow->addWidget(importButton);
    buttonsRow->addWidget(exportButton);
    buttonsRow->addWidget(resetAllButton);
    layout->addLayout(buttonsRow);

    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, this);
    connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
    layout->addWidget(buttons);

    connect(m_search, &QLineEdit::textChanged, this, &ShortcutsDialog::filter);
    connect(m_table, &QTreeWidget::itemSelectionChanged, this, &ShortcutsDialog::refreshButtons);
    connect(m_table, &QTreeWidget::itemDoubleClicked, this, [this](QTreeWidgetItem*, int) { changeSelected(); });
    connect(m_change, &QPushButton::clicked, this, &ShortcutsDialog::changeSelected);
    connect(m_clear, &QPushButton::clicked, this, &ShortcutsDialog::clearSelected);
    connect(m_reset, &QPushButton::clicked, this, &ShortcutsDialog::resetSelected);
    connect(resetAllButton, &QPushButton::clicked, this, &ShortcutsDialog::resetAll);
    connect(importButton, &QPushButton::clicked, this, &ShortcutsDialog::importFile);
    connect(exportButton, &QPushButton::clicked, this, &ShortcutsDialog::exportFile);
    populate();
    m_search->setFocus();
}

void ShortcutsDialog::populate()
{
    QAction* selected = selectedAction();
    m_table->clear();
    QString currentGroup;
    QTreeWidgetItem* groupItem = nullptr;
    QTreeWidgetItem* again = nullptr;
    for (const ShortcutEntry& entry : collectShortcuts(parentWidget(), true)) {
        if (!groupItem || entry.group != currentGroup) {
            currentGroup = entry.group;
            groupItem = new QTreeWidgetItem(m_table, {entry.group, QString()});
            QFont font = groupItem->font(0);
            font.setBold(true);
            groupItem->setFont(0, font);
            groupItem->setFirstColumnSpanned(true);
            groupItem->setExpanded(true);
            groupItem->setFlags(groupItem->flags() & ~Qt::ItemIsSelectable);
        }
        auto* item = new QTreeWidgetItem(groupItem, {entry.command, entry.keys});
        item->setData(0, Qt::UserRole + 1, QVariant::fromValue<QObject*>(entry.action));
        if (entry.action == selected)
            again = item;
    }
    filter(m_search->text());
    if (again) {
        m_table->setCurrentItem(again);
        m_table->scrollToItem(again);
    }
    refreshButtons();
}

QAction* ShortcutsDialog::selectedAction() const
{
    QTreeWidgetItem* item = m_table->currentItem();
    if (!item || item->childCount() > 0)
        return nullptr;
    return qobject_cast<QAction*>(item->data(0, Qt::UserRole + 1).value<QObject*>());
}

void ShortcutsDialog::refreshButtons()
{
    const QAction* action = selectedAction();
    m_change->setEnabled(action != nullptr);
    m_clear->setEnabled(action && !action->shortcuts().isEmpty());
    m_reset->setEnabled(action && action->property(DEFAULTS).isValid()
        && portable(action->shortcuts()) != action->property(DEFAULTS).toStringList());
}

void ShortcutsDialog::changeSelected()
{
    QAction* action = selectedAction();
    if (!action)
        return;

    QDialog editor(this);
    editor.setWindowTitle(tr("Shortcut for %1").arg(cleaned(action->text())));
    auto* layout = new QVBoxLayout(&editor);
    auto* edit = new QKeySequenceEdit(&editor);
    edit->setObjectName(QStringLiteral("shortcutEditor"));
    edit->setKeySequence(action->shortcuts().value(0));
    layout->addWidget(edit);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &editor);
    connect(buttons, &QDialogButtonBox::accepted, &editor, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &editor, &QDialog::reject);
    layout->addWidget(buttons);
    if (editor.exec() != QDialog::Accepted)
        return;
    const QKeySequence chosen = edit->keySequence();
    if (chosen.isEmpty())
        return;

    if (assign(this, parentWidget(), action, chosen))
        populate();
}

bool ShortcutsDialog::assign(QWidget* asker, QWidget* window, QAction* action, const QKeySequence& keys)
{
    // Two commands on the same keys would be ambiguous: offer to move the keys here.
    QStringList names;
    for (const QAction* other : shortcutConflicts(window, action, keys))
        names.append(cleaned(other->text()));
    if (!names.isEmpty()
        && QMessageBox::question(asker, tr("Shortcut already used"),
               tr("%1 is assigned to \"%2\". Assign it to \"%3\" instead?")
                   .arg(keys.toString(QKeySequence::NativeText), names.join(QStringLiteral(", ")), cleaned(action->text())))
            != QMessageBox::Yes)
        return false;
    takeShortcut(window, action, keys);
    return true;
}

void ShortcutsDialog::clearSelected()
{
    clearShortcut(selectedAction());
    populate();
}

void ShortcutsDialog::resetSelected()
{
    QAction* action = selectedAction();
    if (!action)
        return;
    const QList<QKeySequence> builtIn = fromPortable(action->property(DEFAULTS).toStringList());
    QStringList names;
    for (const QKeySequence& one : builtIn)
        for (const QAction* other : shortcutConflicts(parentWidget(), action, one))
            names.append(cleaned(other->text()));
    if (!names.isEmpty()) { // its built-in keys were given to another command since
        if (QMessageBox::question(this, tr("Shortcut already used"),
                tr("%1 is assigned to \"%2\". Assign it to \"%3\" instead?")
                    .arg(QKeySequence::listToString(builtIn, QKeySequence::NativeText), names.join(QStringLiteral(", ")),
                        cleaned(action->text())))
            != QMessageBox::Yes)
            return;
        for (const QKeySequence& one : builtIn)
            takeShortcut(parentWidget(), action, one);
    }
    resetShortcutOverride(action);
    populate();
}

void ShortcutsDialog::resetAll()
{
    if (QMessageBox::question(this, tr("Reset all shortcuts"), tr("Restore every built-in shortcut?")) != QMessageBox::Yes)
        return;
    resetAllShortcuts(parentWidget());
    populate();
}

void ShortcutsDialog::exportFile()
{
    const QString path = QFileDialog::getSaveFileName(this, tr("Export shortcuts"), QStringLiteral("nicbim-shortcuts.json"),
        tr("Shortcuts (*.json)"));
    if (path.isEmpty())
        return;
    QSaveFile file(path);
    if (!file.open(QIODevice::WriteOnly)
        || file.write(QJsonDocument(exportShortcuts(parentWidget())).toJson(QJsonDocument::Indented)) < 0 || !file.commit())
        QMessageBox::warning(this, tr("Export shortcuts"), file.errorString());
}

void ShortcutsDialog::importFile()
{
    const QString path = QFileDialog::getOpenFileName(this, tr("Import shortcuts"), QString(), tr("Shortcuts (*.json)"));
    if (path.isEmpty())
        return;
    QFile file(path);
    QString error;
    if (file.open(QIODevice::ReadOnly))
        error = importShortcuts(parentWidget(), QJsonDocument::fromJson(file.readAll()).object());
    else
        error = file.errorString();
    if (!error.isEmpty())
        QMessageBox::warning(this, tr("Import shortcuts"), error);
    populate();
}

void ShortcutsDialog::filter(const QString& text)
{
    const QString query = text.trimmed();
    for (int i = 0; i < m_table->topLevelItemCount(); ++i) {
        QTreeWidgetItem* group = m_table->topLevelItem(i);
        int visible = 0;
        for (int j = 0; j < group->childCount(); ++j) {
            QTreeWidgetItem* item = group->child(j);
            const bool match = query.isEmpty()
                || item->text(0).contains(query, Qt::CaseInsensitive)
                || item->text(1).contains(query, Qt::CaseInsensitive)
                || group->text(0).contains(query, Qt::CaseInsensitive);
            item->setHidden(!match);
            if (match)
                ++visible;
        }
        group->setHidden(visible == 0);
    }
}

} // namespace kimbim
