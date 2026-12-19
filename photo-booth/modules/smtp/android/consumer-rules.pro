# Jakarta Mail finds its SMTP provider, session classes and data handlers by
# name at runtime (META-INF/javamail.* and ServiceLoader), which R8 can't see,
# so a minified release build would lose them ("NoSuchProviderException: smtp").
-keep class org.eclipse.angus.** { *; }
-keep class jakarta.mail.** { *; }
-keep class jakarta.activation.** { *; }
-dontwarn org.eclipse.angus.**
-dontwarn jakarta.**
