// Pre-script for headless import of Fallout4.exe: turns off the analyzers that cost the most time on a
// 55 MB binary and that function-level decompilation does not need (functions come from .pdata).
// @category CERemake
import ghidra.app.script.GhidraScript;

public class FastAnalysisOptions extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] off = {
            "Decompiler Parameter ID",
            "Decompiler Switch Analysis",
            "Stack",
            "Create Address Tables",
            "Aggressive Instruction Finder",
            "Embedded Media",
        };
        for (String name : off) {
            try {
                setAnalysisOption(currentProgram, name, "false");
                println("analyzer off: " + name);
            } catch (Exception e) {
                println("analyzer not changed: " + name + " (" + e.getMessage() + ")");
            }
        }
    }
}
