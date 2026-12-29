// SPDX-License-Identifier: GPL-3.0-or-later
#include "ExchangeDialog.h"

#include <QDialogButtonBox>
#include <QDir>
#include <QFileDialog>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QLabel>
#include <QLineEdit>
#include <QPushButton>
#include <QSignalBlocker>
#include <QStyle>
#include <QTreeWidget>
#include <QVBoxLayout>

namespace kimbim {

namespace {
constexpr int IdRole = Qt::UserRole + 1;
constexpr int GuidRole = Qt::UserRole + 2;
}

ExchangeDialog::ExchangeDialog(const QJsonObject& review, const QString& file, const QString& sent, Review again, QWidget* parent)
    : QDialog(parent)
    , m_again(std::move(again))
    , m_file(file)
    , m_sentPath(sent)
    , m_summary(new QLabel(this))
    , m_sent(new QLineEdit(this))
    , m_changes(new QTreeWidget(this))
{
    setObjectName(QStringLiteral("exchangeDialog"));
    setWindowTitle(tr("Changes in %1").arg(QFileInfo(file).fileName()));
    resize(860, 560);
    m_summary->setObjectName(QStringLiteral("exchangeSummary"));
    m_summary->setWordWrap(true);
    m_sent->setObjectName(QStringLiteral("exchangeSent"));
    m_sent->setReadOnly(true);
    m_sent->setPlaceholderText(tr("Not chosen: the file is compared with the open model"));
    auto* browse = new QPushButton(tr("Browse..."), this);
    browse->setAutoDefault(false);
    connect(browse, &QPushButton::clicked, this, [this] {
        const QString path = QFileDialog::getOpenFileName(this, tr("The file that was sent"),
            m_sentPath.isEmpty() ? QFileInfo(m_file).path() : m_sentPath, tr("IFC files (*.ifc)"));
        if (!path.isEmpty())
            setSent(path);
    });
    auto* sentRow = new QHBoxLayout;
    auto* sentLabel = new QLabel(tr("Sent file:"), this);
    sentLabel->setToolTip(tr("With it, only what the other program changed is listed, and what changed on both sides is marked"));
    sentRow->addWidget(sentLabel);
    sentRow->addWidget(m_sent, 1);
    sentRow->addWidget(browse);

    m_changes->setObjectName(QStringLiteral("exchangeChanges"));
    m_changes->setColumnCount(3);
    m_changes->setHeaderLabels({tr("Element"), tr("Level"), tr("Change")});
    m_changes->header()->setSectionResizeMode(0, QHeaderView::Interactive);
    m_changes->header()->resizeSection(0, 330);
    m_changes->header()->resizeSection(1, 110);
    m_changes->setUniformRowHeights(true);
    connect(m_changes, &QTreeWidget::itemChanged, this, &ExchangeDialog::count);
    connect(m_changes, &QTreeWidget::currentItemChanged, this, [this](QTreeWidgetItem* item) {
        if (item && !item->data(0, GuidRole).toString().isEmpty())
            emit elementActivated(item->data(0, GuidRole).toString());
    });

    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Cancel, this);
    m_apply = buttons->addButton(tr("Apply"), QDialogButtonBox::AcceptRole);
    m_apply->setObjectName(QStringLiteral("exchangeApply"));
    connect(buttons, &QDialogButtonBox::accepted, this, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
    auto* layout = new QVBoxLayout(this);
    layout->addWidget(m_summary);
    layout->addLayout(sentRow);
    layout->addWidget(m_changes, 1);
    layout->addWidget(buttons);
    fill(review);
}

QString ExchangeDialog::kindText(const QString& kind)
{
    static const QHash<QString, QString> texts = {{QStringLiteral("moved"), tr("Moved")}, {QStringLiteral("shape"), tr("Other shape")},
        {QStringLiteral("level"), tr("Other level")}, {QStringLiteral("properties"), tr("Properties")},
        {QStringLiteral("renamed"), tr("Renamed")}, {QStringLiteral("new_properties"), tr("New properties")},
        {QStringLiteral("added"), tr("New elements")}, {QStringLiteral("deleted"), tr("Missing in the file")}};
    return texts.value(kind, kind);
}

void ExchangeDialog::setSent(const QString& path)
{
    const QJsonObject r = m_again(path);
    if (!r.value("ok").toBool()) {
        m_summary->setText(r.value("error").toString());
        m_apply->setEnabled(false);
        m_changes->clear();
        return;
    }
    m_sentPath = path;
    fill(r);
}

void ExchangeDialog::fill(const QJsonObject& review)
{
    m_sent->setText(QDir::toNativeSeparators(m_sentPath));
    QStringList summary;
    if (!review.value("program").toString().isEmpty())
        summary << review.value("program").toString();
    summary << tr("%1 % of the elements recognised").arg(review.value("identity").toDouble() * 100.0, 0, 'f', 1);
    summary << tr("%n change(s)", nullptr, review.value("total").toInt());
    QString text = summary.join(QStringLiteral(" · "));
    for (const auto& note : review.value("notes").toArray())
        text += QLatin1Char('\n') + note.toString();
    m_summary->setText(text);
    {
        const QSignalBlocker block(m_changes);
        m_changes->clear();
        const QJsonArray changes = review.value("changes").toArray();
        for (const char* kind : {"moved", "shape", "added", "deleted", "level", "properties", "renamed", "new_properties"}) {
            QTreeWidgetItem* top = nullptr;
            for (const auto& v : changes) {
                const QJsonObject c = v.toObject();
                if (c.value("kind").toString() != QLatin1String(kind))
                    continue;
                if (!top) {
                    top = new QTreeWidgetItem(m_changes);
                    top->setFlags(top->flags() | Qt::ItemIsAutoTristate | Qt::ItemIsUserCheckable);
                    QFont bold = top->font(0);
                    bold.setBold(true);
                    top->setFont(0, bold);
                }
                const QString blocked = c.value("blocked").toString();
                const bool conflict = c.value("conflict").toBool();
                QString detail = c.value("detail").toString();
                if (conflict)
                    detail = tr("Changed here too · %1").arg(detail);
                if (!blocked.isEmpty())
                    detail += QStringLiteral(" · ") + blocked;
                auto* item = new QTreeWidgetItem(top, {c.value("label").toString(), c.value("level").toString(), detail});
                item->setData(0, IdRole, c.value("id").toInt());
                item->setData(0, GuidRole, c.value("guid").toString());
                item->setToolTip(2, detail);
                item->setToolTip(0, item->text(0));
                if (conflict)
                    item->setIcon(2, style()->standardIcon(QStyle::SP_MessageBoxWarning));
                if (blocked.isEmpty()) {
                    item->setCheckState(0, c.value("on").toBool() ? Qt::Checked : Qt::Unchecked);
                } else {
                    item->setFlags((item->flags() & ~Qt::ItemIsUserCheckable) | Qt::ItemIsSelectable);
                    item->setForeground(0, palette().color(QPalette::Disabled, QPalette::Text));
                    item->setForeground(2, palette().color(QPalette::Disabled, QPalette::Text));
                }
            }
            if (top) {
                top->setText(0, QStringLiteral("%1 (%2)").arg(kindText(QLatin1String(kind))).arg(top->childCount()));
                top->setExpanded(top->childCount() <= 200);
            }
        }
    }
    count();
}

QJsonArray ExchangeDialog::chosen() const
{
    QJsonArray out;
    for (int i = 0; i < m_changes->topLevelItemCount(); ++i)
        for (int k = 0; k < m_changes->topLevelItem(i)->childCount(); ++k)
            if (const QTreeWidgetItem* item = m_changes->topLevelItem(i)->child(k); item->checkState(0) == Qt::Checked)
                out.append(item->data(0, IdRole).toInt());
    return out;
}

void ExchangeDialog::count()
{
    const int n = int(chosen().size());
    m_apply->setText(n ? tr("Apply %n change(s)", nullptr, n) : tr("Apply"));
    m_apply->setEnabled(n > 0);
}

} // namespace kimbim
