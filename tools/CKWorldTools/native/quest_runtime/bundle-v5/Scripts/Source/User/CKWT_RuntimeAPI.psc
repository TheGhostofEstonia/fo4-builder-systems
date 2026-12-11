Scriptname CKWT_RuntimeAPI Hidden Native

int Function NextRequest() Global Native
string Function GetString(int token, string key) Global Native
int Function GetInt(int token, string key) Global Native
int Function GetCount(int token, string key) Global Native
bool Function CanAct(int token) Global Native
Function PutInt(int token, string key, int value) Global Native
Function PutBool(int token, string key, bool value) Global Native
Function PutFloat(int token, string key, float value) Global Native
Function PutString(int token, string key, string value) Global Native
Function Finish(int token, string error = "") Global Native
