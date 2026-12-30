import com.legoj15.solver.RecipeGraphSolver;
import com.legoj15.solver.RecipeGraphSolver.RecipeInfo;
import com.legoj15.solver.RecipeGraphSolver.Result;
import de.raindancer118.sprawlfix.Reachable;
import java.util.*;

/** Random recipe graphs, cycles and leftover containers included: the filter must never reject what the solver can make. */
public final class ReachableTest {
    record Recipe(String id, List<List<String>> ingredientSlots, String result, int resultCount) implements RecipeInfo<String, String> {}

    public static void main(String[] args) {
        int makeable = 0, rejected = 0;
        for (int seed = 0; seed < 1500; seed++) {
            Random random = new Random(seed);
            int items = 5 + random.nextInt(25);
            Map<String, List<Recipe>> producers = new HashMap<>();
            List<Recipe> all = new ArrayList<>();
            for (int i = 0; i < items * 2; i++) {
                List<List<String>> slots = new ArrayList<>();
                for (int s = 1 + random.nextInt(4); s > 0; s--) {
                    Set<String> options = new LinkedHashSet<>();
                    for (int o = 1 + random.nextInt(3); o > 0; o--) options.add("i" + random.nextInt(items));
                    slots.add(List.copyOf(options));
                }
                Recipe recipe = new Recipe("r" + i, slots, "i" + random.nextInt(items), 1 + random.nextInt(4));
                all.add(recipe);
                producers.computeIfAbsent(recipe.result(), k -> new ArrayList<>()).add(recipe);
            }
            Map<String, String> leftovers = Map.of("i0", "i1", "i2", "i3");
            Map<String, Long> stock = new HashMap<>();
            for (int i = random.nextInt(6); i > 0; i--) stock.put("i" + random.nextInt(items), (long) random.nextInt(12));

            var solver = new RecipeGraphSolver<String, String>(i -> producers.getOrDefault(i, List.of()), leftovers::get, 32, 128);
            var reachable = Reachable.index(producers).from(stock, leftovers::get);
            for (Recipe recipe : all) {
                boolean solved = solver.solveLong(recipe, stock) instanceof Result.Success;
                boolean impossible = reachable.rulesOut(recipe.id());
                if (solved && impossible) throw new AssertionError("seed " + seed + ": rejected makeable " + recipe);
                if (solved) makeable++;
                if (impossible) rejected++;
            }
            if (reachable.rulesOut("not a recipe")) throw new AssertionError("unknown recipes must go to the solver");
        }
        if (makeable < 1000 || rejected < 1000) throw new AssertionError("test is too weak: " + makeable + "/" + rejected);
        System.out.println("PASS | " + makeable + " makeable kept, " + rejected + " impossible rejected");
    }
}
