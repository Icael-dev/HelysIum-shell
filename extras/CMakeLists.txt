# Version
add_executable(version version.cpp)
target_compile_definitions(version PRIVATE
    PROJECT_NAME="${PROJECT_NAME}"
    VERSION="${VERSION}"
    GIT_REVISION="${GIT_REVISION}"
    DISTRIBUTOR="${DISTRIBUTOR}"
)
install(TARGETS version DESTINATION "${INSTALL_LIBDIR}")

# SleepConfig D-Bus system helper (org.helysium.SleepConfig)
find_package(Qt6 REQUIRED COMPONENTS Core DBus)
add_executable(helysium-sleep-config
    sleep-config/sleepconfigcontroller.cpp
    sleep-config/main.cpp
)
set_target_properties(helysium-sleep-config PROPERTIES AUTOMOC ON)
target_link_libraries(helysium-sleep-config PRIVATE Qt6::Core Qt6::DBus)
install(TARGETS helysium-sleep-config DESTINATION "${INSTALL_LIBDIR}")
