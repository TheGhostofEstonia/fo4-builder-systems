// Disassemble address ranges (flow-following from a start address) without full analysis.
// args: <ranges file: "flowStart rangeStart rangeEnd" hex per line> <output file>
// @category Analysis
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import java.io.*;
import java.nio.file.*;

public class DisasmRange extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        try (PrintWriter out = new PrintWriter(new FileWriter(args[1]))) {
            for (String line : Files.readAllLines(Paths.get(args[0]))) {
                String[] p = line.trim().split("\\s+");
                if (p.length < 3) continue;
                Address flow = toAddr(Long.parseUnsignedLong(p[0], 16));
                Address a = toAddr(Long.parseUnsignedLong(p[1], 16));
                Address b = toAddr(Long.parseUnsignedLong(p[2], 16));
                disassemble(flow);
                out.println("// ---- " + line);
                InstructionIterator it = currentProgram.getListing().getInstructions(new AddressSet(a, b), true);
                while (it.hasNext()) {
                    Instruction ins = it.next();
                    out.println(ins.getAddress() + ": " + ins.toString());
                }
            }
        }
    }
}
