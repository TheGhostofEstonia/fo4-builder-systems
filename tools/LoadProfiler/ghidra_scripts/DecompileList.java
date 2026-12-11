// Decompile a list of functions (one hex address per line, optional "label") without running full auto-analysis.
// args: <address list file> <output file>
// @category Analysis
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public class DecompileList extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        List<String> lines = Files.readAllLines(Paths.get(args[0]));
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        try (PrintWriter out = new PrintWriter(new FileWriter(args[1]))) {
            for (String line : lines) {
                line = line.trim();
                if (line.isEmpty()) continue;
                String[] parts = line.split("\\s+", 2);
                Address a = toAddr(Long.parseUnsignedLong(parts[0].replace("0x", ""), 16));
                Function f = getFunctionAt(a);
                if (f == null) {
                    disassemble(a);
                    f = createFunction(a, null);
                }
                out.println("//==================== " + line);
                if (f == null) { out.println("// could not create function"); continue; }
                DecompileResults r = ifc.decompileFunction(f, 90, monitor);
                if (r != null && r.decompileCompleted()) out.println(r.getDecompiledFunction().getC());
                else out.println("// decompile failed: " + (r == null ? "null" : r.getErrorMessage()));
                out.flush();
            }
        }
        ifc.dispose();
    }
}
