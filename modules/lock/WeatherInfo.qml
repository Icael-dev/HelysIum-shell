import QtQuick
import HelysIum.Config
import qs.components
import qs.services
import qs.modules.lock.weather

StyledRect {
    id: root

    required property int rootHeight
    readonly property bool showForecast: shouldShowForecast(rootHeight, width, Tokens.sizes.lock.showForecastHeight)
    readonly property bool compactLayout: showForecast && rootHeight < 840

    function shouldShowForecast(availHeight: real, cardWidth: real, tokenThreshold: real): bool {
        const effectiveHeight = Math.min(tokenThreshold, 700);
        return availHeight >= effectiveHeight && cardWidth >= 220;
    }

    implicitHeight: {
        const base = brief.implicitHeight + brief.anchors.topMargin;
        if (showForecast)
            return base + (compactLayout ? Tokens.spacing.small : Tokens.spacing.largeIncreased) + forecast.implicitHeight + forecast.anchors.margins;
        return base + brief.anchors.topMargin;
    }
    radius: Tokens.rounding.extraExtraLarge
    color: Colours.tPalette.m3surfaceContainer

    Timer {
        running: true
        triggeredOnStart: true
        repeat: true
        interval: 900000 // 15 minutes
        onTriggered: Weather.reload()
    }

    BriefInfo {
        id: brief

        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: root.compactLayout ? Tokens.padding.medium : Tokens.padding.extraLarge

        rootHeight: root.rootHeight
        compact: root.compactLayout
    }

    Loader {
        id: forecast

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: root.compactLayout ? Tokens.padding.small : Tokens.padding.large

        active: root.showForecast
        asynchronous: true

        sourceComponent: Forecast {}
    }
}
