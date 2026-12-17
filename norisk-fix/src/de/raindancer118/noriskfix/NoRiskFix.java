package de.raindancer118.noriskfix;

import net.neoforged.fml.ModList;
import net.neoforged.fml.common.Mod;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

/**
 * NoRisk skips vanilla's entity outline pass when nothing glows. Vanilla re-binds the main framebuffer in that pass,
 * and Distant Horizons relies on it: without it, terrain and entities vanish from whole frames.
 */
@Mod("noriskfix")
public final class NoRiskFix {
    private static final Logger LOG = LogManager.getLogger("NoRiskFix");

    public NoRiskFix() {
        if (!ModList.get().isLoaded("nrcabstraction") || !ModList.get().isLoaded("distanthorizons")) return;
        try {
            Class.forName("gg.norisk.abstraction.perf.FramePerf").getField("outlineGate").setBoolean(null, false);
            LOG.info("NoRisk outline gate disabled for Distant Horizons");
        } catch (ReflectiveOperationException e) {
            LOG.warn("NoRisk outline gate not found, terrain may flicker with Distant Horizons", e);
        }
    }
}
