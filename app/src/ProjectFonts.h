// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QString>
#include <QStringList>

namespace kimbim {

// D419: the open project's font files (the bridge's `font_paths`) registered with Qt, so drawings, sheets
// and their PDF exports print with the project's families (QPdfWriter embeds them). A file is registered
// once per process. Returns how many new files were registered; `failed` lists the files Qt refused.
int registerProjectFonts(QStringList* failed = nullptr);

// The same for a list of font files (a folder's .ttf/.otf, or paths given on the command line).
int registerFontFiles(const QStringList& paths, QStringList* failed = nullptr);

} // namespace kimbim
