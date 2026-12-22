cmake_minimum_required(VERSION 3.16)
project(fhb_smooth_motion CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

find_package(Vulkan REQUIRED)
find_package(Threads REQUIRED)

add_executable(fhb_feed fhb_feed.cpp)
target_link_libraries(fhb_feed Vulkan::Vulkan ${CMAKE_DL_LIBS})

add_library(VkLayer_FHB_capture SHARED fhb_capture.cpp)
target_include_directories(VkLayer_FHB_capture PRIVATE ${Vulkan_INCLUDE_DIRS})
target_link_libraries(VkLayer_FHB_capture Threads::Threads)
set_target_properties(VkLayer_FHB_capture PROPERTIES CXX_VISIBILITY_PRESET hidden)
configure_file(VkLayer_FHB_capture.json ${CMAKE_BINARY_DIR}/VkLayer_FHB_capture.json COPYONLY)
