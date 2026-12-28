// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QSet>
#include <QStringList>
#include <QWidget>

class QComboBox;
class QLabel;
class QTimer;
class QToolButton;
class QHBoxLayout;
class QAction;

namespace kimbim {

// The bottom bar (D71), left to right: the current pen (pen sets come in step 3), the active layer,
// the visible layers, the zoom, the selection and the status messages.
class StatusStrip : public QWidget {
    Q_OBJECT
public:
    explicit StatusStrip(QWidget* parent = nullptr);
    void setLayers(const QStringList& all, const QString& active, const QSet<QString>& hidden);
    void setZoom(double percent);              // < 0: not shown (drawing tabs)
    void setSelection(const QString& summary); // "" when nothing is selected
    void showMessage(const QString& text, int timeoutMs = 0);
    void clearMessage();
    QString message() const;
    QString zoomText() const { return m_zoomText; }
    QString selectionText() const;
    QString layersText() const { return m_layersText; } // "visible/all"
    // D73: the current pen (number, colour, weight in mm).
    void setPen(int number, const QColor& color, double weight);
    // D73: the purposes and the current one (the drop-down left of the pen).
    void setPurposes(const QStringList& names, const QString& current);
    // D74: the renovation status new elements get ("existing", "demolish" or "new").
    void setStatusForNew(const QString& status);
    // D98: buttons for window actions (grid snap): toggles beside the zoom.
    void addToggle(QAction* action);
    // D102 phase 2: the live agent session ("" hides it); connected shows the Disconnect button.
    void setAgentStatus(const QString& text, bool connected);

    // D413: what the check while drawing found; clicking it asks for the list. Hidden at 0.
    void setLiveIssues(int count, const QString& newest, const QString& details);

signals:
    void liveIssuesRequested();
    void agentDisconnectRequested();
    void activeLayerRequested(const QString& layer);
    void layerVisibilityToggled(const QString& layer, bool visible);
    void penRequested(); // the pen button: pick a pen
    void purposeRequested(const QString& name);
    void graphicsPopupRequested(); // the "..." button: this purpose's pen set, visibility, overrides, layers
    void statusForNewRequested(const QString& status);

private:
    QComboBox* m_statusForNew;
    QComboBox* m_purpose;
    QToolButton* m_pen;
    QComboBox* m_layer;
    QToolButton* m_layers;
    QHBoxLayout* m_toggles;
    QLabel* m_zoom;
    QLabel* m_selection;
    QLabel* m_agent = nullptr;
    QToolButton* m_agentOff = nullptr;
    QToolButton* m_live = nullptr;
    QLabel* m_message;
    QTimer* m_timer;
    QString m_zoomText, m_layersText;
};

} // namespace kimbim
