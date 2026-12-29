/* When its maximized window is restored after being minimized, CrealityScan works out
 * its client area from the monitor nearest to where Wine parks minimized windows, at
 * -32000: the leftmost one, not the one the window is on. It corrects itself, but Unity
 * has then already asked for a window of that monitor's size, which hides part of the
 * title bar when the leftmost monitor is narrower. Use the window's own monitor instead. */
static WNDPROC app_proc;
static BOOL unicode;
static LRESULT app(HWND w,UINT m,WPARAM a,LPARAM b){return unicode?CallWindowProcW(app_proc,w,m,a,b):CallWindowProcA(app_proc,w,m,a,b);}
static LRESULT CALLBACK window_proc(HWND window,UINT message,WPARAM wparam,LPARAM lparam){
 if(message!=WM_NCCALCSIZE||!wparam||!lparam)return app(window,message,wparam,lparam);
 RECT *client=&((NCCALCSIZE_PARAMS*)lparam)->rgrc[0],wanted=*client;
 LRESULT result=app(window,message,wparam,lparam);
 HMONITOR right=MonitorFromRect(&wanted,MONITOR_DEFAULTTONEAREST);
 MONITORINFO info;RECT area;info.cbSize=sizeof(info);
 if(IsZoomed(window)&&MonitorFromRect(client,MONITOR_DEFAULTTONEAREST)!=right&&
    GetMonitorInfoW(right,&info)&&IntersectRect(&area,&wanted,&info.rcWork))*client=area;
 return result;
}
static BOOL CALLBACK find_window(HWND window,LPARAM found){
 WCHAR name[16];DWORD process;
 GetWindowThreadProcessId(window,&process);
 if(process!=GetCurrentProcessId()||!GetClassNameW(window,name,16)||lstrcmpW(name,L"UnityWndClass"))return TRUE;
 *(HWND*)found=window;return FALSE;
}
static BOOL in_unity(LONG_PTR procedure){
 HMODULE owner=NULL,unity=GetModuleHandleW(L"UnityPlayer.dll");
 return !procedure||(unity&&GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
    (LPCWSTR)procedure,&owner)&&owner==unity);
}
/* The app replaces Unity's window procedure at startup: wrap the app's, never Unity's,
 * and keep the window's ANSI or Unicode kind so text input is unaffected. */
static DWORD WINAPI install_window_fix(void *unused){
 (void)unused;
 for(int i=0;i<480;i++,Sleep(250)){
  HWND window=NULL;
  EnumWindows(find_window,(LPARAM)&window);
  if(!window||in_unity(GetWindowLongPtrW(window,GWLP_WNDPROC))||in_unity(GetWindowLongPtrA(window,GWLP_WNDPROC)))continue;
  unicode=IsWindowUnicode(window);
  app_proc=(WNDPROC)(unicode?GetWindowLongPtrW(window,GWLP_WNDPROC):GetWindowLongPtrA(window,GWLP_WNDPROC));
  if(unicode)SetWindowLongPtrW(window,GWLP_WNDPROC,(LONG_PTR)window_proc);
  else SetWindowLongPtrA(window,GWLP_WNDPROC,(LONG_PTR)window_proc);
  return 0;
 }
 return 0;
}
