// SPDX-License-Identifier: GPL-3.0-or-later
#include "ToolbarDialog.h"

#include "Preferences.h"
#include "ShortcutsDialog.h"
#include "ToolPalette.h"

#include <QAction>
#include <QDialogButtonBox>
#include <QDropEvent>
#include <QHeaderView>
#include <QKeySequenceEdit>
#include <QLineEdit>
#include <QMessageBox>
#include <QPointer>
#include <QPushButton>
#include <QSignalBlocker>
#include <QStyledItemDelegate>
#include <QTimer>
#include <QTreeWidget>
#include <QVBoxLayout>

#include <functional>

namespace kimbim {

namespace {

constexpr int kAction = Qt::UserRole + 1;

// The rows move by dragging; QTreeWidget has no signal for the end of a move.
class ToolTable : public QTreeWidget {
public:
    using QTreeWidget::QTreeWidget;
    std::function<void()> moved;

protected:
    void dropEvent(QDropEvent* event) override
    {
        QTreeWidget::dropEvent(event);
        if (moved)
            moved();
    }
};

// The shortcut column's editor: press the new keys.
class KeysDelegate : public QStyledItemDelegate {
public:
    using QStyledItemDelegate::QStyledItemDelegate;
    std::function<QKeySequence(const QModelIndex&)> read;
    std::function<void(const QModelIndex&, const QKeySequence&)> write;

    QWidget* createEditor(QWidget* parent, const QStyleOptionViewItem&, const QModelIndex& index) const override
    {
        if (index.column() != 1)
            return nullptr;
        auto* edit = new QKeySequenceEdit(parent);
        edit->setObjectName(QStringLiteral("toolShortcutEditor"));
        edit->setMaximumSequenceLength(1);
        edit->setClearButtonEnabled(true);
        connect(edit, &QKeySequenceEdit::editingFinished, this, [this, edit] {
            auto* self = const_cast<KeysDelegate*>(this);
            emit self->commitData(edit);
            emit self->closeEditor(edit);
        });
        return edit;
    }
    void setEditorData(QWidget* editor, const QModelIndex& index) const override
    {
        static_cast<QKeySequenceEdit*>(editor)->setKeySequence(read(index));
    }
    void setModelData(QWidget* editor, QAbstractItemModel*, const QModelIndex& index) const override
    {
        write(index, static_cast<QKeySequenceEdit*>(editor)->keySequence());
    }
};

} // namespace

ToolbarDialog::ToolbarDialog(ToolPalette* palette, QWidget* window)
    : QDialog(window)
    , m_palette(palette)
    , m_window(window)
{
    setObjectName(QStringLiteral("toolbarDialog"));
    setWindowTitle(tr("Customize tools"));
    resize(380, 620);

    auto* layout = new QVBoxLayout(this);
    m_search = new QLineEdit(this);
    m_search->setObjectName(QStringLiteral("toolbarSearch"));
    m_search->setClearButtonEnabled(true);
    m_search->setPlaceholderText(tr("Search tools or keys"));
    layout->addWidget(m_search);

    auto* table = new ToolTable(this);
    m_table = table;
    m_table->setObjectName(QStringLiteral("toolbarTable"));
    m_table->setColumnCount(2);
    m_table->setHeaderLabels({tr("Tool"), tr("Shortcut")});
    m_table->setRootIsDecorated(false);
    m_table->setUniformRowHeights(true);
    m_table->setIconSize(QSize(18, 18));
    m_table->setDragDropMode(QAbstractItemView::InternalMove);
    m_table->setEditTriggers(QAbstractItemView::EditKeyPressed);
    m_table->header()->setStretchLastSection(false);
    m_table->header()->setSectionsMovable(false);
    m_table->header()->setSectionResizeMode(0, QHeaderView::Stretch);
    m_table->header()->setSectionResizeMode(1, QHeaderView::Fixed);
    m_table->header()->resizeSection(1, 130);
    auto* keys = new KeysDelegate(m_table);
    keys->read = [this](const QModelIndex& index) {
        return actionOf(m_table->topLevelItem(index.row()))->shortcut();
    };
    keys->write = [this](const QModelIndex& index, const QKeySequence& sequence) {
        // Later: a question about a conflict must not open while the editor closes.
        QPointer<QAction> action = actionOf(m_table->topLevelItem(index.row()));
        QTimer::singleShot(0, this, [this, action, sequence] {
            if (action)
                setShortcut(action, sequence);
        });
    };
    m_table->setItemDelegate(keys);
    layout->addWidget(m_table, 1);

    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, this);
    QPushButton* reset = buttons->addButton(tr("Reset..."), QDialogButtonBox::ResetRole);
    reset->setObjectName(QStringLiteral("toolbarReset"));
    for (QAbstractButton* b : buttons->buttons())
        static_cast<QPushButton*>(b)->setAutoDefault(false); // Enter belongs to the list
    layout->addWidget(buttons);

    connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
    connect(reset, &QPushButton::clicked, this, [this] {
        if (QMessageBox::question(this, tr("Reset tools"), tr("Restore the default tools, order and shortcuts?"))
            == QMessageBox::Yes)
            resetAll();
    });
    connect(m_search, &QLineEdit::textChanged, this, &ToolbarDialog::filter);
    connect(m_table, &QTreeWidget::itemChanged, this, [this](QTreeWidgetItem*, int column) {
        if (column == 0)
            apply();
    });
    connect(m_table, &QTreeWidget::itemClicked, this, [this](QTreeWidgetItem* item, int column) {
        if (column == 1)
            m_table->editItem(item, 1);
    });
    table->moved = [this] { apply(); };
    populate();
}

QAction* ToolbarDialog::actionOf(const QTreeWidgetItem* item)
{
    return qobject_cast<QAction*>(item->data(0, kAction).value<QObject*>());
}

void ToolbarDialog::populate()
{
    const QSignalBlocker quiet(m_table);
    m_table->clear();
    const QStringList shown = m_palette->tools();
    const QList<QAction*> all = m_palette->allActions();
    QList<QAction*> rows; // the shown ones in their order, then the rest
    for (const QString& name : shown)
        for (QAction* a : all)
            if (a->objectName() == name)
                rows << a;
    for (QAction* a : all)
        if (!rows.contains(a))
            rows << a;
    for (QAction* a : std::as_const(rows)) {
        auto* item = new QTreeWidgetItem(m_table, {a->iconText(), QString()});
        item->setIcon(0, a->icon());
        item->setData(0, kAction, QVariant::fromValue<QObject*>(a));
        item->setFlags(Qt::ItemIsEnabled | Qt::ItemIsSelectable | Qt::ItemIsUserCheckable | Qt::ItemIsDragEnabled
            | Qt::ItemIsEditable); // no drop on a row: only between rows
        item->setCheckState(0, shown.contains(a->objectName()) ? Qt::Checked : Qt::Unchecked);
    }
    refreshKeys();
    filter(m_search->text());
}

void ToolbarDialog::refreshKeys()
{
    const QSignalBlocker quiet(m_table);
    for (int i = 0; i < m_table->topLevelItemCount(); ++i) {
        QTreeWidgetItem* item = m_table->topLevelItem(i);
        item->setText(1, QKeySequence::listToString(actionOf(item)->shortcuts(), QKeySequence::NativeText));
    }
    m_table->viewport()->update();
}

void ToolbarDialog::apply()
{
    QStringList names, known;
    for (int i = 0; i < m_table->topLevelItemCount(); ++i) {
        const QTreeWidgetItem* item = m_table->topLevelItem(i);
        known << actionOf(item)->objectName();
        if (item->checkState(0) == Qt::Checked)
            names << known.last();
    }
    for (const QString& name : m_palette->tools())
        if (!known.contains(name))
            names << name; // a tool of another build
    m_palette->setTools(names);
}

void ToolbarDialog::setShortcut(QAction* action, const QKeySequence& keys)
{
    if (keys == action->shortcut())
        return;
    if (keys.isEmpty())
        clearShortcut(action);
    else
        ShortcutsDialog::assign(this, m_window, action, keys);
    refreshKeys();
}

void ToolbarDialog::resetAll()
{
    resetShortcuts(m_window, m_palette->allActions());
    m_palette->setTools(Preferences::defaultToolbar());
    populate();
}

void ToolbarDialog::filter(const QString& text)
{
    const QString query = text.trimmed();
    for (int i = 0; i < m_table->topLevelItemCount(); ++i) {
        QTreeWidgetItem* item = m_table->topLevelItem(i);
        item->setHidden(!query.isEmpty() && !item->text(0).contains(query, Qt::CaseInsensitive)
            && !item->text(1).contains(query, Qt::CaseInsensitive));
    }
}

} // namespace kimbim
