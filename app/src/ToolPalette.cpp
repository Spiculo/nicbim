// SPDX-License-Identifier: GPL-3.0-or-later
#include "ToolPalette.h"

#include "Icons.h"

#include <QAction>
#include <QActionGroup>
#include <QContextMenuEvent>
#include <QGridLayout>
#include <QHelpEvent>
#include <QMenu>
#include <QMouseEvent>
#include <QPainter>
#include <QScrollArea>
#include <QStyleOptionToolButton>
#include <QStylePainter>
#include <QToolButton>
#include <QToolTip>
#include <QVBoxLayout>

#include <algorithm>
#include <utility>

namespace kimbim {

namespace {

constexpr int kCell = 28; // an icon button's side

// A palette button: its label elided to the cell, a letter icon when the action has none, and a tooltip
// with the tool's name, shortcut and description.
class PaletteButton : public QToolButton {
public:
    using QToolButton::QToolButton;

protected:
    void paintEvent(QPaintEvent*) override
    {
        QStylePainter p(this);
        QStyleOptionToolButton opt;
        initStyleOption(&opt);
        const QIcon icon = opt.icon.isNull() ? letterIcon(text()) : opt.icon;
        if (toolButtonStyle() == Qt::ToolButtonIconOnly) {
            opt.icon = icon;
            p.drawComplexControl(QStyle::CC_ToolButton, opt);
            return;
        }
        // The style centres icon and label in the cell; a palette reads better left-aligned.
        opt.text.clear();
        opt.icon = QIcon();
        p.drawComplexControl(QStyle::CC_ToolButton, opt);
        const QSize is = iconSize();
        const QRect ir(5, (height() - is.height()) / 2, is.width(), is.height());
        icon.paint(&p, ir, Qt::AlignCenter, isEnabled() ? QIcon::Normal : QIcon::Disabled,
            isChecked() ? QIcon::On : QIcon::Off);
        const int left = ir.right() + 6;
        const int room = std::max(width() - left - 3, 0);
        QString label = text();
        label.replace(QStringLiteral("&&"), QStringLiteral("&"));
        p.setPen(palette().color(isEnabled() ? QPalette::Active : QPalette::Disabled, QPalette::ButtonText));
        p.drawText(QRect(left, 0, room, height()), Qt::AlignLeft | Qt::AlignVCenter,
            fontMetrics().elidedText(label, Qt::ElideRight, room));
    }

    bool event(QEvent* e) override
    {
        if (e->type() == QEvent::ToolTip && defaultAction()) {
            QToolTip::showText(static_cast<QHelpEvent*>(e)->globalPos(), tipFor(defaultAction()), this);
            return true;
        }
        return QToolButton::event(e);
    }

private:
    static QString tipFor(const QAction* a)
    {
        QString tip = QStringLiteral("<b>%1</b>").arg(a->iconText().toHtmlEscaped());
        if (!a->shortcut().isEmpty())
            tip += QStringLiteral("&nbsp;&nbsp;<span style=\"opacity:0.7\">%1</span>")
                       .arg(a->shortcut().toString(QKeySequence::NativeText).toHtmlEscaped());
        if (!a->toolTip().isEmpty() && a->toolTip() != a->iconText())
            tip += QStringLiteral("<br>") + a->toolTip().toHtmlEscaped();
        return QStringLiteral("<p style=\"white-space:pre-wrap\">%1</p>").arg(tip);
    }
};

} // namespace

ToolPalette::ToolPalette(QWidget* parent)
    : QWidget(parent)
{
    setObjectName(QStringLiteral("toolPalette"));
    auto* outer = new QVBoxLayout(this);
    outer->setContentsMargins(0, 0, 0, 0);
    outer->setSizeConstraint(QLayout::SetNoConstraint); // minimumSizeHint: one column, not the scroll area's
    m_scroll = new QScrollArea(this);
    m_scroll->setWidgetResizable(true);
    m_scroll->setFrameShape(QFrame::NoFrame);
    m_scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    m_scroll->setMinimumSize(0, 0);
    m_scroll->setFocusPolicy(Qt::NoFocus);
    m_body = new QWidget(m_scroll);
    m_grid = new QGridLayout(m_body);
    m_grid->setContentsMargins(3, 2, 3, 3);
    m_grid->setSpacing(1);
    m_scroll->setWidget(m_body);
    m_scroll->viewport()->installEventFilter(this);
    outer->addWidget(m_scroll);

    m_menu = new QMenu(this);
    m_menu->setObjectName(QStringLiteral("paletteMenu"));
    m_remove = m_menu->addAction(QString());
    m_remove->setObjectName(QStringLiteral("actionPaletteRemove"));
    m_remove->setVisible(false);
    connect(m_remove, &QAction::triggered, this, [this] {
        QStringList left = m_tools;
        left.removeAll(m_remove->data().toString());
        setTools(left);
    });
    m_menu->addSeparator();
    m_looks = new QActionGroup(this);
    const struct {
        Mode mode;
        const char* name;
        QString text;
    } looks[] = {{Mode::Icons, "actionPaletteIcons", tr("&Icons only")},
        {Mode::IconsAndLabels, "actionPaletteLabels", tr("Icons and &labels")},
        {Mode::List, "actionPaletteList", tr("&List")}};
    for (const auto& l : looks) {
        QAction* a = m_menu->addAction(l.text);
        a->setObjectName(QLatin1String(l.name));
        a->setCheckable(true);
        a->setChecked(l.mode == m_mode);
        m_looks->addAction(a);
        const Mode mode = l.mode;
        connect(a, &QAction::triggered, this, [this, mode] { setMode(mode); });
    }
}

QSize ToolPalette::minimumSizeHint() const
{
    const QMargins m = m_grid->contentsMargins();
    return QSize(kCell + m.left() + m.right(), kCell + m.top() + m.bottom());
}

QString ToolPalette::iconName(const QAction* action)
{
    QString n = action->objectName();
    if (n.startsWith(QLatin1String("action")))
        n = n.mid(6);
    if (n.endsWith(QLatin1String("Tool")))
        n.chop(4);
    QString out = QStringLiteral("tool");
    for (const QChar c : std::as_const(n)) {
        if (c.isUpper())
            out += QLatin1Char('-');
        out += c.toLower();
    }
    return out;
}

void ToolPalette::addGroup(const QString& id, const QList<QAction*>& actions)
{
    Group g{id, {}};
    for (QAction* a : actions)
        if (a) {
            if (a->icon().isNull()) // D90: :/icons/tool-<name>.svg, "actionSlabOpeningTool" -> "tool-slab-opening"
                a->setIcon(themedIcon(iconName(a)));
            g.actions << a;
        }
    m_groups.append(g);
    rebuild();
}

QStringList ToolPalette::groups() const
{
    QStringList out;
    for (const Group& g : m_groups)
        out << g.id;
    return out;
}

QList<QAction*> ToolPalette::actions(const QString& id) const
{
    for (const Group& g : m_groups)
        if (g.id == id)
            return g.actions;
    return {};
}

QList<QAction*> ToolPalette::allActions() const
{
    QList<QAction*> out;
    for (const Group& g : m_groups)
        out << g.actions;
    return out;
}

QAction* ToolPalette::find(const QString& name) const
{
    for (const Group& g : m_groups)
        for (QAction* a : g.actions)
            if (a->objectName() == name)
                return a;
    return nullptr;
}

void ToolPalette::setTools(const QStringList& names)
{
    QStringList wanted = names;
    wanted.removeDuplicates();
    if (wanted == m_tools)
        return;
    m_tools = wanted;
    rebuild();
    emit toolsChanged(m_tools);
}

QToolButton* ToolPalette::buttonFor(const QAction* action) const
{
    for (QToolButton* b : m_buttons)
        if (b->defaultAction() == action)
            return b;
    return nullptr;
}

void ToolPalette::styleButton(QToolButton* b) const
{
    const bool icons = m_mode == Mode::Icons;
    b->setToolButtonStyle(icons ? Qt::ToolButtonIconOnly : Qt::ToolButtonTextBesideIcon);
    b->setIconSize(QSize(18, 18));
    b->setSizePolicy(icons ? QSizePolicy::Fixed : QSizePolicy::Ignored, QSizePolicy::Fixed);
    b->setFixedHeight(icons ? kCell : 24);
    b->setMinimumWidth(kCell);
    b->setMaximumWidth(icons ? kCell : QWIDGETSIZE_MAX);
}

void ToolPalette::rebuild()
{
    m_pressed = nullptr;
    m_dragging = false;
    for (QToolButton* b : std::as_const(m_buttons)) {
        b->hide();
        b->deleteLater(); // the change can come from a button's own menu
    }
    m_buttons.clear();
    for (const QString& name : std::as_const(m_tools)) {
        QAction* a = find(name);
        if (!a)
            continue;
        auto* b = new PaletteButton(m_body);
        b->setObjectName(QStringLiteral("toolButton"));
        b->setAutoRaise(true);
        b->setFocusPolicy(Qt::NoFocus); // the view keeps the keyboard
        b->setDefaultAction(a);
        b->installEventFilter(this);
        connect(b, &QToolButton::clicked, this, &ToolPalette::used);
        styleButton(b);
        b->show();
        m_buttons << b;
    }
    relayout(true);
}

void ToolPalette::relayout(bool force)
{
    const QMargins m = m_grid->contentsMargins();
    const int avail = m_scroll->viewport()->width() - m.left() - m.right() + m_grid->spacing();
    int cols = 1;
    if (m_mode == Mode::Icons)
        cols = std::max(1, avail / (kCell + m_grid->spacing()));
    else if (m_mode == Mode::IconsAndLabels)
        cols = std::max(1, avail / 90);
    if (cols == m_columns && !force)
        return;
    m_columns = cols;
    while (QLayoutItem* item = m_grid->takeAt(0))
        delete item;
    for (int c = 0; c < m_grid->columnCount(); ++c)
        m_grid->setColumnStretch(c, 0);
    for (int r = 0; r < m_grid->rowCount(); ++r)
        m_grid->setRowStretch(r, 0);
    for (int i = 0; i < m_buttons.size(); ++i)
        m_grid->addWidget(m_buttons.at(i), i / cols, i % cols);
    if (m_mode == Mode::Icons)
        m_grid->setColumnStretch(cols, 1); // icons keep to the left
    else
        for (int c = 0; c < cols; ++c)
            m_grid->setColumnStretch(c, 1);
    m_grid->setRowStretch(int(m_buttons.size()) / cols + 1, 1);
}

void ToolPalette::moveButton(int from, int to)
{
    m_buttons.move(from, to);
    // The names of tools this build doesn't have keep their places.
    int next = 0;
    for (QString& name : m_tools)
        if (find(name))
            name = m_buttons.at(next++)->defaultAction()->objectName();
    relayout(true);
    m_grid->activate();
}

bool ToolPalette::dragButton(QToolButton* b, QEvent* event)
{
    if (event->type() == QEvent::MouseButtonPress) {
        m_pressed = static_cast<QMouseEvent*>(event)->button() == Qt::LeftButton ? b : nullptr;
        m_dragging = false;
    } else if (event->type() == QEvent::MouseMove && b == m_pressed) {
        const auto* e = static_cast<QMouseEvent*>(event);
        if (!m_dragging && b->rect().marginsAdded({4, 4, 4, 4}).contains(e->position().toPoint()))
            return false; // a click that trembles stays a click
        m_dragging = true;
        b->setDown(false);
        b->raise();
        const QPoint at = m_body->mapFromGlobal(e->globalPosition().toPoint());
        for (int i = 0; i < m_buttons.size(); ++i)
            if (m_buttons.at(i) != b && m_buttons.at(i)->geometry().contains(at)) {
                moveButton(int(m_buttons.indexOf(b)), i);
                break;
            }
        m_scroll->ensureWidgetVisible(b, 0, kCell);
        return true;
    } else if (event->type() == QEvent::MouseButtonRelease && b == m_pressed) {
        m_pressed = nullptr;
        if (m_dragging) {
            m_dragging = false;
            emit toolsChanged(m_tools);
            return true; // not a click
        }
    }
    return false;
}

bool ToolPalette::eventFilter(QObject* watched, QEvent* event)
{
    if (watched == m_scroll->viewport() && event->type() == QEvent::Resize)
        relayout();
    else if (auto* b = qobject_cast<QToolButton*>(watched); b && dragButton(b, event))
        return true;
    return QWidget::eventFilter(watched, event);
}

void ToolPalette::contextMenuEvent(QContextMenuEvent* event)
{
    const auto* b = qobject_cast<QToolButton*>(childAt(event->pos()));
    const QAction* tool = b ? b->defaultAction() : nullptr;
    m_remove->setVisible(tool);
    if (tool) {
        m_remove->setText(tr("&Remove %1").arg(tool->iconText()));
        m_remove->setData(tool->objectName());
    }
    m_menu->popup(event->globalPos());
    event->accept();
}

void ToolPalette::setMode(Mode mode)
{
    const bool changed = mode != m_mode;
    m_mode = mode;
    for (QAction* a : m_looks->actions())
        a->setChecked(a->objectName() == (mode == Mode::Icons ? QLatin1String("actionPaletteIcons")
                : mode == Mode::List ? QLatin1String("actionPaletteList") : QLatin1String("actionPaletteLabels")));
    for (QToolButton* b : std::as_const(m_buttons))
        styleButton(b);
    relayout(true);
    if (changed)
        emit modeChanged(mode);
}

QString ToolPalette::modeKey(Mode mode)
{
    switch (mode) {
    case Mode::IconsAndLabels:
        return QStringLiteral("labels");
    case Mode::List:
        return QStringLiteral("list");
    default:
        return QStringLiteral("icons");
    }
}

ToolPalette::Mode ToolPalette::modeFromKey(const QString& key)
{
    if (key == QLatin1String("labels"))
        return Mode::IconsAndLabels;
    if (key == QLatin1String("list"))
        return Mode::List;
    return Mode::Icons;
}

} // namespace kimbim
