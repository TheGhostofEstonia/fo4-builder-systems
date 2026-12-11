Add-Type -ErrorAction SilentlyContinue @'
using System;
using System.Runtime.InteropServices;
public static class Keys {
  [StructLayout(LayoutKind.Sequential)] struct KEYBDINPUT { public ushort vk; public ushort scan; public uint flags; public uint time; public IntPtr extra; }
  [StructLayout(LayoutKind.Explicit, Size = 40)] struct INPUT { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KEYBDINPUT ki; }
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] static extern uint SendInput(uint n, INPUT[] inputs, int size);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr w);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr w, out RECT r);
  [DllImport("user32.dll")] static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
  public static void Focus(IntPtr w) { keybd_event(0x12, 0x38, 0, UIntPtr.Zero); SetForegroundWindow(w); keybd_event(0x12, 0x38, 2, UIntPtr.Zero); }
  public static void Tap(ushort scan) {
    uint ext = (scan & 0xE000) == 0xE000 ? 1u : 0u;
    var down = new INPUT { type = 1 }; down.ki.scan = (ushort)(scan & 0xFF); down.ki.flags = 8 | ext;
    var up = new INPUT { type = 1 }; up.ki.scan = (ushort)(scan & 0xFF); up.ki.flags = 8 | 2 | ext;
    SendInput(1, new[] { down }, 40); System.Threading.Thread.Sleep(80); SendInput(1, new[] { up }, 40);
  }
}
'@
