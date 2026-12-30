package de.raindancer118.sprawlfix.mixin;

import com.legoj15.sprawlcrafting.craft.CraftPlanner;
import com.legoj15.solver.RecipeGraphSolver.RecipeInfo;
import de.raindancer118.sprawlfix.Reachable;
import java.lang.ref.WeakReference;
import java.util.List;
import java.util.Map;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.crafting.RecipeHolder;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** SprawlCrafting makes a new session after every inventory change and classifies each unlocked recipe with it. */
@Mixin(value = CraftPlanner.Session.class, remap = false)
abstract class SessionMixin {
    // One per grid size. SprawlCrafting caches the producers per grid too, so identity tells them apart.
    @Unique private static final WeakReference<?>[] sprawlfix$producers = new WeakReference<?>[2];
    @Unique private static final Reachable.Index<?>[] sprawlfix$indexes = new Reachable.Index<?>[2];
    @Unique private static int sprawlfix$next;

    @Shadow @Final private Map<Item, List<RecipeInfo<?, Item>>> producers;
    @Shadow @Final private Map<Item, Long> inventory;
    @Unique private Reachable<Item> sprawlfix$reachable;

    @Inject(method = "classify", at = @At("HEAD"), cancellable = true)
    private void sprawlfix$skipImpossible(RecipeHolder<?> target, CallbackInfoReturnable<CraftPlanner.Craftability> result) {
        if (sprawlfix$reachable == null) {
            sprawlfix$reachable = sprawlfix$index(producers).from(inventory,
                    item -> item.hasCraftingRemainingItem() ? item.getCraftingRemainingItem() : null);
        }
        if (sprawlfix$reachable.rulesOut(target.id())) result.setReturnValue(CraftPlanner.Craftability.UNSOLVABLE);
    }

    @Unique
    @SuppressWarnings("unchecked")
    private static synchronized Reachable.Index<Item> sprawlfix$index(Map<Item, List<RecipeInfo<?, Item>>> producers) {
        for (int i = 0; i < 2; i++) {
            if (sprawlfix$producers[i] != null && sprawlfix$producers[i].get() == producers) return (Reachable.Index<Item>) sprawlfix$indexes[i];
        }
        Reachable.Index<Item> index = Reachable.index(producers);
        sprawlfix$producers[sprawlfix$next] = new WeakReference<>(producers);
        sprawlfix$indexes[sprawlfix$next] = index;
        sprawlfix$next ^= 1;
        return index;
    }
}
