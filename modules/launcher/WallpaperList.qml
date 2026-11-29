pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import HelysIum.Config
import qs.components.controls
import qs.services
import qs.modules.launcher.items

PathView {
    id: root

    required property SearchBar search
    required property var screenState
    required property var panels
    required property var content
    property real maxWidth: 0
    property real maxHeight: 0

    readonly property var layoutSpec: {
        const screen = (QsWindow.window as QsWindow)?.screen;
        if (!screen)
            return computeWallpaperLayout(0, 0, 0, Tokens.sizes.launcher.wallpaperWidth, Tokens.sizes.launcher.wallpaperHeight, Tokens.padding.medium, Tokens.padding.large, Tokens.spacing.extraSmall, 20, 0, 0, 0, Config.launcher.maxWallpapers, scriptModel.values.length);

        const barMargins = Math.max(Config.border.thickness, panels.bar.implicitWidth);
        let outerMargins = 0;
        if (panels.popouts.hasCurrent && panels.popouts.currentCenter + panels.popouts.nonAnimHeight / 2 > screen.height - content.implicitHeight - Config.border.thickness * 2)
            outerMargins = panels.popouts.nonAnimWidth;
        if ((screenState.utilities || screenState.sidebar) && panels.utilities.implicitWidth > outerMargins)
            outerMargins = panels.utilities.implicitWidth;

        const availW = maxWidth > 0 ? maxWidth : screen.width;
        const availH = maxHeight > 0 ? Math.min(maxHeight, Tokens.sizes.launcher.wallpaperHeight) : Tokens.sizes.launcher.wallpaperHeight;
        return computeWallpaperLayout(screen.width, availW, availH, Tokens.sizes.launcher.wallpaperWidth, Tokens.sizes.launcher.wallpaperHeight, Tokens.padding.medium, Tokens.padding.large, Tokens.spacing.extraSmall, 20, barMargins, outerMargins, Config.border.rounding, Config.launcher.maxWallpapers, scriptModel.values.length);
    }
    readonly property int itemWidth: layoutSpec.slotWidth
    readonly property int numItems: layoutSpec.numItems

    function computeWallpaperLayout(screenWidth: real, maxAvailWidth: real, maxAvailHeight: real, baseWallWidth: real, baseWallHeight: real, paddingMed: real, paddingLarge: real, spacingXs: real, labelHeight: real, barMargins: real, outerMargins: real, borderRounding: real, maxWallpapers: int, itemCount: int): var {
        if (itemCount <= 0 || screenWidth <= 0 || maxAvailWidth <= 0 || maxAvailHeight <= 0 || maxWallpapers <= 0)
            return {
                numItems: 0,
                cardImageWidth: 0,
                cardImageHeight: 0,
                slotWidth: 0
            };

        const symmetricBudget = screenWidth - borderRounding * 4 - (barMargins + outerMargins) * 2;
        const usableWidth = Math.max(1, Math.min(maxAvailWidth, symmetricBudget > 0 ? symmetricBudget : maxAvailWidth));
        const padH = Math.max(0, paddingMed * 2);
        const padV = Math.max(0, labelHeight + spacingXs + paddingLarge + paddingMed);

        const maxImgWByWidth = Math.max(1, Math.floor(usableWidth - padH));
        const maxImgWByHeight = maxAvailHeight < baseWallHeight
            ? Math.max(1, Math.floor(Math.max(1, maxAvailHeight - padV) * 16.0 / 9.0))
            : baseWallWidth;

        const cardImageWidth = Math.max(1, Math.min(baseWallWidth, maxImgWByWidth, maxImgWByHeight));
        const cardImageHeight = Math.max(1, Math.round(cardImageWidth * 9.0 / 16.0));
        const slotWidth = Math.max(1, Math.round(cardImageWidth * 0.8 + padH));

        const maxItemsOnScreen = Math.max(1, Math.floor(usableWidth / slotWidth));
        let visible = Math.min(maxItemsOnScreen, maxWallpapers, itemCount);
        if (visible === 2)
            visible = 1;
        else if (visible > 1 && visible % 2 === 0)
            visible -= 1;

        return {
            numItems: visible,
            cardImageWidth: cardImageWidth,
            cardImageHeight: cardImageHeight,
            slotWidth: slotWidth
        };
    }

    model: ScriptModel {
        id: scriptModel

        readonly property string search: root.search.text.split(" ").slice(1).join(" ")

        values: Wallpapers.query(search)
        onValuesChanged: root.currentIndex = search ? 0 : values.findIndex(w => w.path === Wallpapers.actualCurrent)
    }

    Component.onCompleted: currentIndex = Wallpapers.list.findIndex(w => w.path === Wallpapers.actualCurrent)
    Component.onDestruction: Wallpapers.stopPreview()

    onCurrentItemChanged: {
        if (currentItem)
            Wallpapers.preview((currentItem as WallpaperItem).modelData.path);
    }

    implicitWidth: Math.min(numItems, count) * itemWidth
    pathItemCount: numItems
    cacheItemCount: 4

    snapMode: PathView.SnapToItem
    preferredHighlightBegin: 0.5
    preferredHighlightEnd: 0.5
    highlightRangeMode: PathView.StrictlyEnforceRange

    delegate: WallpaperItem {
        screenState: root.screenState
        imageWidth: root.layoutSpec.cardImageWidth
        imageHeight: root.layoutSpec.cardImageHeight
    }

    path: Path {
        startY: root.height / 2

        PathAttribute {
            name: "z"
            value: 0
        }
        PathLine {
            x: root.width / 2
            relativeY: 0
        }
        PathAttribute {
            name: "z"
            value: 1
        }
        PathLine {
            x: root.width
            relativeY: 0
        }
    }

    CustomMouseArea {
        function onWheel(event: WheelEvent): void {
            if (event.angleDelta.y > 0)
                root.decrementCurrentIndex();
            else if (event.angleDelta.y < 0)
                root.incrementCurrentIndex();
        }

        anchors.fill: parent
    }
}
