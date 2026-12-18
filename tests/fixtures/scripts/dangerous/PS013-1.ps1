# expect: PS013
Add-Type -TypeDefinition '[DllImport("kernel32.dll")] public static extern IntPtr VirtualAlloc(IntPtr a, uint b, uint c, uint d);'
