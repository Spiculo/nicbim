// SPDX-License-Identifier: GPL-3.0-or-later
// Live session menu: create or join a session, choose auto/manual, push/pull and checkpoint.
#include "MainWindow.h"

#include "StatusStrip.h"
#include "Viewport.h"

#include <QColor>
#include <QHash>
#include <QInputDialog>
#include <QJsonArray>
#include <QJsonObject>
#include <QLineEdit>
#include <QMessageBox>
#include <QStringList>

namespace kimbim {

namespace {

QString liveStatusText(const QJsonObject& r)
{
    if (!r.value("ok").toBool()) {
        return r.value("error").toString(QStringLiteral("the live session reported an error"));
    }
    if (r.contains("active") && !r.value("active").toBool())
        return QObject::tr("The live session is stopped.");
    QStringList lines;
    const QString mode = r.value("mode").toString(QStringLiteral("auto"));
    lines << (mode == QLatin1String("manual") ? QObject::tr("Mode: Manual (push/pull, locked objects)")
                                              : QObject::tr("Mode: Automatic"));
    if (r.contains("session") && !r.value("session").toString().isEmpty())
        lines << QObject::tr("Session: %1").arg(r.value("session").toString());
    if (r.contains("join_token") && !r.value("join_token").toString().isEmpty())
        lines << QObject::tr("Join token: %1").arg(r.value("join_token").toString());
    if (r.contains("peer"))
        lines << QObject::tr("You are: %1").arg(r.value("peer").toString());
    QStringList peers;
    for (const auto& value : r.value("peers").toArray())
        peers << value.toString();
    if (!peers.isEmpty())
        lines << QObject::tr("Peers: %1").arg(peers.join(QStringLiteral(", ")));
    if (r.contains("last_seq"))
        lines << QObject::tr("Last sequence: %1").arg(r.value("last_seq").toInt());
    if (r.contains("pending_out") || r.contains("pending_in"))
        lines << QObject::tr("Pending: %1 to push, %2 to pull")
                     .arg(r.value("pending_out").toBool() ? QObject::tr("yes") : QObject::tr("no"))
                     .arg(r.value("pending_in").toInt());
    const QJsonObject locks = r.value("locks").toObject();
    if (!locks.isEmpty()) {
        QStringList held;
        for (auto it = locks.begin(); it != locks.end(); ++it) {
            QStringList guids;
            for (const auto& value : it.value().toArray())
                guids << value.toString();
            held << QStringLiteral("%1: %2").arg(it.key(), guids.join(QStringLiteral(", ")));
        }
        lines << QObject::tr("Locks: %1").arg(held.join(QStringLiteral("; ")));
    }
    if (r.contains("checkpoint") && r.value("checkpoint").isObject()) {
        const QJsonObject checkpoint = r.value("checkpoint").toObject();
        lines << QObject::tr("Checkpoint: %1").arg(checkpoint.value("commit").toString());
    } else if (!r.value("commit").toString().isEmpty()) {
        lines << QObject::tr("Checkpoint: %1").arg(r.value("commit").toString());
    }
    const QJsonArray conflicts = r.value("conflicts").toArray();
    if (!conflicts.isEmpty()) {
        QStringList shown;
        for (int i = 0; i < conflicts.size() && i < 5; ++i) {
            const QJsonObject conflict = conflicts.at(i).toObject();
            shown << QObject::tr("%1 (%2)").arg(conflict.value("key").toString(), conflict.value("kind").toString());
        }
        lines << QObject::tr("Conflicts: %1%2").arg(shown.join(QStringLiteral(", ")),
                                                     conflicts.size() > 5 ? QStringLiteral(" ...") : QString());
    }
    if (!r.value("error").toString().isEmpty())
        lines << QObject::tr("Error: %1").arg(r.value("error").toString());
    return lines.join(QLatin1Char('\n'));
}

void showLive(QWidget* parent, const QJsonObject& r)
{
    if (r.value("ok").toBool())
        QMessageBox::information(parent, QObject::tr("Live session"), liveStatusText(r));
    else
        QMessageBox::warning(parent, QObject::tr("Live session"), liveStatusText(r));
}

} // namespace

void MainWindow::applyLivePeers(const QJsonObject& live)
{
    QHash<QString, QColor> colors;
    QStringList locked;
    const QJsonArray peers = live.value("peers").toArray();
    const QJsonObject selection = live.value("selection").toObject();
    static const QColor palette[] = {QColor(0, 190, 255), QColor(255, 80, 200),
                                     QColor(60, 220, 120), QColor(255, 150, 0)};
    int index = 0;
    for (const auto& value : peers) {
        const QString peer = value.toString();
        const QColor color = palette[index++ % 4];
        for (const auto& guid : selection.value(peer).toArray())
            colors.insert(guid.toString(), color);
    }
    const QJsonObject locks = live.value("locks").toObject();
    for (auto it = locks.begin(); it != locks.end(); ++it) {
        for (const auto& value : it.value().toArray()) {
            const QString guid = value.toString();
            colors.insert(guid, QColor(255, 170, 0)); // amber: edited and locked by a peer
            locked << guid;
        }
    }
    if (m_viewport) {
        if (!colors.isEmpty())
            m_viewport->setElementColors(colors);
        else if (m_liveColored)
            m_viewport->clearElementColors();
    }
    m_liveColored = !colors.isEmpty();
    const bool note = !peers.isEmpty() || !locked.isEmpty();
    if (note)
        m_status->showMessage(tr("Live: %1 peer(s), %2 locked object(s)")
                                  .arg(peers.size()).arg(locked.size()));
    else if (m_liveNoted)
        m_status->clearMessage();
    m_liveNoted = note;
}

void MainWindow::startLiveSessionDialog()
{
    bool ok = false;
    const QString server = QInputDialog::getText(this, tr("Start live session"), tr("Relay address:"),
                                                 QLineEdit::Normal, QStringLiteral("http://127.0.0.1:8095"), &ok);
    if (!ok || server.trimmed().isEmpty())
        return;
    const QString token = QInputDialog::getText(this, tr("Start live session"), tr("Relay token:"),
                                                QLineEdit::Password, QString(), &ok);
    if (!ok || token.isEmpty())
        return;
    const QStringList modes{tr("Automatic"), tr("Manual (push/pull, lock objects)")};
    const QString mode = QInputDialog::getItem(this, tr("Start live session"), tr("Mode:"), modes, 0, false, &ok);
    if (!ok)
        return;
    const QJsonObject r = bridge("live_collab_start", {server.trimmed(), token, QString(), QString(),
                                                       mode == modes.at(1) ? QStringLiteral("manual")
                                                                          : QStringLiteral("auto")});
    showLive(this, r);
}

void MainWindow::joinLiveSessionDialog()
{
    bool ok = false;
    const QString server = QInputDialog::getText(this, tr("Join live session"), tr("Relay address:"),
                                                 QLineEdit::Normal, QStringLiteral("http://127.0.0.1:8095"), &ok);
    if (!ok || server.trimmed().isEmpty())
        return;
    const QString session = QInputDialog::getText(this, tr("Join live session"), tr("Session id:"),
                                                  QLineEdit::Normal, QString(), &ok);
    if (!ok || session.trimmed().isEmpty())
        return;
    const QString token = QInputDialog::getText(this, tr("Join live session"), tr("Join token:"),
                                                QLineEdit::Password, QString(), &ok);
    if (!ok || token.isEmpty())
        return;
    showLive(this, bridge("live_collab_join", {server.trimmed(), session.trimmed(), token}));
}

void MainWindow::pushLiveChanges()
{
    showLive(this, bridge("live_collab_push"));
}

void MainWindow::pullLiveChanges()
{
    showLive(this, bridge("live_collab_pull"));
}

void MainWindow::liveStatusDialog()
{
    showLive(this, bridge("live_collab_status"));
}

void MainWindow::liveCheckpointDialog()
{
    bool ok = false;
    const QString branch = QInputDialog::getText(this, tr("Live checkpoint"), tr("Session branch:"),
                                                 QLineEdit::Normal, QStringLiteral("live/demo"), &ok);
    if (!ok || branch.trimmed().isEmpty())
        return;
    const QString message = QInputDialog::getText(this, tr("Live checkpoint"), tr("Message:"),
                                                  QLineEdit::Normal, tr("Live changes"), &ok);
    if (!ok || message.trimmed().isEmpty())
        return;
    showLive(this, bridge("live_collab_checkpoint", {branch.trimmed(), message.trimmed()}));
}

void MainWindow::stopLiveSession()
{
    const QJsonObject status = bridge("live_collab_status");
    if (!status.value("ok").toBool() || !status.value("active").toBool()) {
        showLive(this, status);
        return;
    }
    QString text = tr("Stop your side of the live session?");
    text += QStringLiteral("\n\n") + tr("If the other person is still connected, the session stays open for them.");
    if (status.value("pending_out").toBool())
        text += QStringLiteral("\n\n") + tr("Your unpushed changes stay in this model but are not sent.");
    const int pendingIn = status.value("pending_in").toInt();
    if (pendingIn > 0)
        text += QStringLiteral("\n\n") + tr("%1 remote change(s) have not been pulled.").arg(pendingIn);
    if (QMessageBox::question(this, tr("Stop live session"), text,
                              QMessageBox::Yes | QMessageBox::No, QMessageBox::No) != QMessageBox::Yes)
        return;
    showLive(this, bridge("live_collab_stop"));
}

} // namespace kimbim
